"use client"

import { useEffect, useMemo, useRef, useState } from "react"
import {
  ArrowLeft,
  Download,
  Eye,
  FileText,
  Paperclip,
  Sparkles,
  Undo2,
} from "lucide-react"
import { toast } from "sonner"
import { Button } from "@workspace/ui/components/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@workspace/ui/components/dialog"
import { PageHeader } from "../PageHeader"
import { uploadApplicationDocument } from "@/services/application-documents.service"
import { kinds, saveNote, type Memory } from "@/services/assistant.service"
import {
  canvasLayout,
  exportResume,
  studio,
  type EditorialReview,
  type ModelChoice,
  type Review,
  type Term,
} from "@/services/studio.service"
import { Report } from "./Report"
import { ProviderDialog } from "./ProviderDialog"
import { SaveResume } from "./SaveResume"
import { Changes, History } from "./Changes"
import {
  addToSection,
  editSection,
  plain,
  resolve,
  sectionSources,
  withSource,
  type Snapshot,
  differences,
} from "./canvas"

type Props = {
  snapshot: Snapshot
  initial: Review
  back: (work?: Snapshot) => void
  source: string
}

type Selection = { start: number; end: number }
type Target = { sectionId: string; start: number; end: number; text: string }
type Proposal = EditorialReview & { target: Target }

function emptyReview(lang: "pt" | "en"): Review {
  return {
    score: 0,
    scores: [0, 0, 0, 0],
    terms: [],
    impact: [],
    tips: [],
    coverage: 0,
    lang,
    providers: [],
  }
}

function pageBreaksIn(text: string, starts: string[]) {
  const lines = text.split("\n")
  const found: { page: number; line: string }[] = []
  const normalize = (value: string) => value.replace(/^\s*[•*–-]\s*/, "").replace(/\s+/g, " ").trim().toLocaleLowerCase()
  for (let page = 1; page < starts.length; page++) {
    const marker = normalize(starts[page] ?? "")
    const line = lines.find((candidate) => {
      const value = normalize(candidate)
      return marker && value && (value.startsWith(marker.slice(0, 50)) || marker.startsWith(value.slice(0, 50)))
    })
    found.push({ page: page + 1, line: line?.trim() || starts[page] || "Next paragraph" })
  }
  return found
}

export function CanvasEditor({ snapshot, initial, back, source }: Props) {
  const [doc, setDoc] = useState(snapshot)
  const [report, setReport] = useState(initial.terms ? initial : emptyReview(initial.lang))
  const [terms, setTerms] = useState<Term[] | undefined>()
  const [letter, setLetter] = useState(snapshot.letter)
  const [format, setFormat] = useState("pdf")
  const [busy, setBusy] = useState("")
  const [scoreBusy, setScoreBusy] = useState(false)
  const [scoreFailed, setScoreFailed] = useState(false)
  const [undo, setUndo] = useState<Snapshot>()
  const [preview, setPreview] = useState("")
  const [pageStarts, setPageStarts] = useState<string[]>([])
  const [layoutBusy, setLayoutBusy] = useState(false)
  const [proposal, setProposal] = useState<Proposal>()
  const [choices, setChoices] = useState<Record<number, boolean>>({})
  const [choosing, setChoosing] = useState(false)
  const [instructions, setInstructions] = useState("")
  const [target, setTarget] = useState<Target>()
  const [notes, setNotes] = useState<Memory[]>([])
  const [included, setIncluded] = useState<number[]>([])
  const [selection, setSelection] = useState<Record<string, Selection>>({})
  const [libraryOpen, setLibraryOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const [tab, setTab] = useState<"Resume" | "Cover letter">("Resume")
  const selectionRef = useRef<Record<string, Selection>>({})
  const resumeText = useMemo(() => doc.sections.map((section) => section.text).join("\n"), [doc.sections])

  useEffect(() => {
    setDoc(snapshot)
    setLetter(snapshot.letter)
    setReport(initial.terms ? initial : emptyReview(initial.lang))
    setTerms(undefined)
    setUndo(undefined)
    setProposal(undefined)
    setChoices({})
    setTarget(undefined)
    setSelection({})
    selectionRef.current = {}
  }, [snapshot, initial])

  useEffect(() => {
    if (!preview) return
    return () => URL.revokeObjectURL(preview)
  }, [preview])

  useEffect(() => {
    if (!doc.original.job.trim() && !terms?.length) return
    const controller = new AbortController()
    setScoreBusy(true)
    const timer = setTimeout(async () => {
      const result = await studio<Review>(
        "review",
        {
          ...doc.original,
          cv: resumeText,
          ...(terms ? { terms } : {}),
        },
        controller.signal
      )
      if (controller.signal.aborted) return
      if (result.data) {
        setReport(result.data)
        setScoreFailed(false)
      } else {
        setScoreFailed(true)
      }
      setScoreBusy(false)
    }, 450)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [doc.original, resumeText, terms])

  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      setLayoutBusy(true)
      const result = await canvasLayout(resumeText, doc.template, controller.signal)
      if (controller.signal.aborted) return
      if (result.data) setPageStarts(result.data)
      else setPageStarts([])
      setLayoutBusy(false)
    }, 700)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [resumeText, doc.template])

  useEffect(() => {
    const controller = new AbortController()
    void studio<Memory[]>("context", doc.original, controller.signal).then((result) => {
      if (!controller.signal.aborted) setNotes(result.data ?? [])
    })
    return () => controller.abort()
  }, [doc.original])

  const text = tab === "Cover letter" ? letter : resumeText
  const hasJob = !!doc.original.job.trim()
  const pageBreaks = useMemo(() => pageBreaksIn(resumeText, pageStarts), [resumeText, pageStarts])
  const evidenceNotes = notes.filter((note) => ["achievement", "project", "background"].includes(note.kind))
  const canEdit = !busy && !proposal

  function commit(next: Snapshot) {
    setUndo(doc)
    setDoc(next)
  }

  function editText(sectionId: string, value: string) {
    const sourceLabel = "Manual edits"
    setUndo(doc)
    setDoc((current) => {
      const { doc: sourced, index } = withSource(current, sourceLabel)
      return {
        ...sourced,
        sections: sourced.sections.map((section) =>
          section.id === sectionId ? editSection(section, value, index) : section
        ),
      }
    })
  }

  function addEvidence(value: string, label = "Candidate-provided evidence", sectionTitle?: string) {
    if (!value.trim()) return
    const title = sectionTitle ?? (report.lang === "pt" ? "Destaques" : "Highlights")
    commit(addToSection(doc, title, value, label))
    toast.success("Evidence added to the resume")
  }

  async function updateRequirements(next: Term[]) {
    setBusy("Updating requirements")
    const result = await studio<Review>("review", { ...doc.original, cv: resumeText, terms: next })
    setBusy("")
    if (!result.data) return toast.error(result.error)
    setTerms(next)
    setReport(result.data)
    setScoreFailed(false)
  }

  async function startRewrite(section: Snapshot["sections"][number]) {
    const range = selectionRef.current[section.id]
    const hasSelection = !!range && range.end > range.start
    const start = hasSelection ? range.start : 0
    const end = hasSelection ? range.end : section.text.length
    const excerpt = section.text.slice(start, end)
    if (!excerpt.trim()) return toast.error("Select text or choose a section with content.")
    setTarget({ sectionId: section.id, start, end, text: excerpt })
    setInstructions("")
    setIncluded(evidenceNotes.slice(0, 8).map((note) => note.id))
    setChoosing(true)
  }

  async function rewrite(choice: ModelChoice) {
    if (!target) return
    setChoosing(false)
    setBusy(choice.provider === "codex" ? "Reviewing with Codex" : "Rewriting excerpt")
    const result = await studio<EditorialReview>("rewrite", {
      ...doc.original,
      cv: target.text,
      ...(report.terms.length ? { terms: report.terms.map(({ label, weight, source }) => ({ label, weight, source })) } : {}),
      fragment: true,
      suggest: true,
      instructions,
      notes: evidenceNotes
        .filter((note) => included.includes(note.id))
        .map(({ id, version }) => ({ id, version })),
      ...choice,
    })
    setBusy("")
    if (!result.data) return toast.error(result.error)
    setChoices({})
    setProposal({ ...result.data, target })
  }

  function decide(index: number, accepted: boolean) {
    setChoices((current) => ({ ...current, [index]: accepted }))
  }

  function applyProposal() {
    if (!proposal) return
    const edits = resolve(
      // Keep the same edit groups as the comparison view so each decision maps to one change.
      differences(proposal.target.text, proposal.draft),
      choices
    )
    const current = doc.sections.find((section) => section.id === proposal.target.sectionId)
    if (!current) return toast.error("This section has changed. Generate the suggestion again.")
    const nextText = current.text.slice(0, proposal.target.start) + edits + current.text.slice(proposal.target.end)
    const sourceLabel = "AI rewrite"
    const { doc: sourced, index } = withSource(doc, sourceLabel)
    commit({
      ...sourced,
      sections: sourced.sections.map((section) =>
        section.id === current.id ? editSection(section, nextText, index) : section
      ),
    })
    setProposal(undefined)
    setTarget(undefined)
    setChoices({})
    toast.success("Accepted changes are in the resume")
  }

  async function previewPdf() {
    setBusy("Preparing PDF preview")
    try {
      const file = await exportResume(text, doc.template, "pdf", doc.name)
      setPreview(URL.createObjectURL(file))
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not prepare the PDF.")
    } finally {
      setBusy("")
    }
  }

  async function download() {
    setBusy("Exporting document")
    try {
      const file = await exportResume(text, doc.template, format, doc.name)
      const url = URL.createObjectURL(file)
      const link = document.createElement("a")
      link.href = url
      link.download = file.name
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 30_000)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Export failed.")
    } finally {
      setBusy("")
    }
  }

  async function attach() {
    if (!doc.job_id) return
    setBusy("Attaching to job")
    try {
      const file = await exportResume(text, doc.template, format, doc.name)
      const result = await uploadApplicationDocument(doc.job_id, {
        file,
        name: file.name,
        document_type: tab === "Cover letter" ? "cover_letter" : "resume",
      })
      if (result.error) throw new Error(result.error)
      toast.success("Attached to application")
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not attach the file.")
    } finally {
      setBusy("")
    }
  }

  async function generateLetter() {
    setBusy("Writing cover letter")
    const result = await studio<{ draft: string; letter: string }>("draft", {
      ...doc.original,
      cv: plain(doc),
      ...(report.terms.length ? { terms: report.terms.map(({ label, weight, source }) => ({ label, weight, source })) } : {}),
    })
    setBusy("")
    if (!result.data) return toast.error(result.error)
    setLetter(result.data.letter)
    setTab("Cover letter")
  }

  async function keepMemory(memory: string) {
    setSaving(true)
    const result = await saveNote({ text: memory, kind: "achievement", scope: "resume" }, undefined, "resume-studio")
    setSaving(false)
    if (result.error) return toast.error(result.error)
    setNotes((current) => [result.data!, ...current])
    toast.success("Evidence saved to your knowledge")
  }

  return (
    <div className="studio canvas-editor">
      <PageHeader title={doc.name} subtitle={[doc.original.role, doc.original.company].filter(Boolean).join(" · ")}>
        <Button variant="outline" disabled={!canEdit} onClick={() => back(doc)}>
          <ArrowLeft />
          Back to studio
        </Button>
        <Button variant="outline" size="sm" disabled={!canEdit} onClick={() => setTab(tab === "Resume" ? "Cover letter" : "Resume")}>
          <FileText />
          {tab === "Resume" ? "Cover letter" : "Resume"}
        </Button>
      </PageHeader>

      <div className="canvas-toolbar" aria-label="Document actions">
        <div className="canvas-toolbar-group">
          <label className="canvas-template">
            Template
            <select
              value={doc.template}
              aria-label="Document template"
              onChange={(event) => setDoc((current) => ({ ...current, template: event.target.value as Snapshot["template"] }))}
            >
              <option value="modern">Modern</option>
              <option value="classic">Classic</option>
            </select>
          </label>
          <Button size="sm" variant="outline" disabled={!undo || !!busy || !!proposal} onClick={() => { if (undo) { setDoc(undo); setUndo(undefined) } }}>
            <Undo2 />
            Undo edit
          </Button>
          <History snapshot={doc} restore={back} disabled={!!busy || !!proposal} />
        </div>
        <div className="canvas-toolbar-group">
          {doc.job_id && (
            <Button size="sm" variant="outline" disabled={!!busy || !text.trim()} onClick={attach}>
              <Paperclip /> Attach
            </Button>
          )}
          {tab === "Resume" && <Button size="sm" variant="outline" disabled={!!busy || !text.trim()} onClick={() => setLibraryOpen(true)}>Save to profile</Button>}
          <Button size="sm" variant="outline" disabled={!!busy || !text.trim()} onClick={previewPdf}>
            <Eye /> PDF preview
          </Button>
          <label className="canvas-format">
            Export as
            <select value={format} aria-label="Export format" onChange={(event) => setFormat(event.target.value)}>
              <option value="pdf">PDF</option>
              <option value="docx">DOCX</option>
            </select>
          </label>
          <Button size="sm" disabled={!!busy || !text.trim()} onClick={download}>
            <Download /> Download
          </Button>
        </div>
      </div>

      {libraryOpen && (
        <SaveResume
          name={doc.name}
          cv={plain(doc)}
          template={doc.template}
          format={format}
          jobId={doc.job_id ?? 0}
          close={() => setLibraryOpen(false)}
        />
      )}

      {choosing && (
        <ProviderDialog providers={report.providers} onClose={() => setChoosing(false)} send={rewrite}>
          <label className="grid gap-1.5 text-sm font-medium">
            What should change in this excerpt?
            <textarea
              autoFocus
              rows={3}
              maxLength={2000}
              value={instructions}
              onChange={(event) => setInstructions(event.target.value)}
              placeholder="Make the impact clearer, keep the facts, and lead with the result."
            />
          </label>
          {evidenceNotes.length > 0 && (
            <details className="rounded-md border p-3 text-sm">
              <summary className="cursor-pointer font-medium">Use knowledge as evidence · {included.length} selected</summary>
              <div className="mt-2 grid max-h-52 gap-2 overflow-y-auto">
                {evidenceNotes.slice(0, 8).map((note) => (
                  <label key={note.id} className="flex items-start gap-2 border-t py-2">
                    <input
                      type="checkbox"
                      className="mt-1 accent-primary"
                      checked={included.includes(note.id)}
                      onChange={(event) => setIncluded((current) => event.target.checked ? [...current, note.id].slice(-8) : current.filter((id) => id !== note.id))}
                    />
                    <span className="wrap-anywhere"><span className="block text-xs text-muted-foreground">{kinds[note.kind]}</span>{note.text}</span>
                  </label>
                ))}
              </div>
            </details>
          )}
        </ProviderDialog>
      )}

      <Dialog open={!!preview} onOpenChange={(open) => { if (!open) setPreview("") }}>
        <DialogContent className="studio max-h-[92dvh] sm:max-w-5xl">
          <DialogHeader><DialogTitle>PDF preview · {doc.name}</DialogTitle></DialogHeader>
          {preview && <iframe className="canvas-pdf-preview" title="Exact exported resume PDF" src={preview + "#toolbar=0&view=FitH"} />}
          <a className="text-sm underline" href={preview} target="_blank" rel="noreferrer">Open PDF in a new tab</a>
        </DialogContent>
      </Dialog>

      <div className="studio-review canvas-layout">
        <main className="canvas-document" aria-label="Resume canvas">
          <section className="canvas-paper-shell">
            <div className="canvas-document-heading">
              <div>
                <p className="canvas-eyebrow">{tab === "Resume" ? "Resume draft" : "Cover letter"}</p>
                <h2>{tab === "Resume" ? doc.original.role || "Resume" : "Cover letter"}</h2>
              </div>
              <div className="canvas-tabs" role="group" aria-label="Document">
                <button type="button" aria-pressed={tab === "Resume"} onClick={() => setTab("Resume")}>Resume</button>
                <button type="button" aria-pressed={tab === "Cover letter"} onClick={() => setTab("Cover letter")}>Cover letter</button>
              </div>
            </div>

            {tab === "Resume" ? (
              <div className="canvas-sections">
                {doc.sections.map((section) => {
                  const selected = selection[section.id]
                  const hasSelection = !!selected && selected.end > selected.start
                  return (
                    <section className="canvas-section" key={section.id}>
                      <div className="canvas-section-heading">
                        <h3>{section.title}</h3>
                        <Button size="sm" variant="outline" disabled={!!busy || !!proposal} onClick={() => void startRewrite(section)}>
                          <Sparkles />
                          {hasSelection ? "Rewrite selection" : "Rewrite section"}
                        </Button>
                      </div>
                      <textarea
                        className={"canvas-section-input " + doc.template}
                        aria-label={`${section.title} section text`}
                        value={section.text}
                        maxLength={40_000}
                        disabled={!canEdit}
                        onSelect={(event) => {
                          const range = { start: event.currentTarget.selectionStart, end: event.currentTarget.selectionEnd }
                          selectionRef.current[section.id] = range
                          setSelection((current) => ({ ...current, [section.id]: range }))
                        }}
                        onKeyUp={(event) => {
                          const range = { start: event.currentTarget.selectionStart, end: event.currentTarget.selectionEnd }
                          selectionRef.current[section.id] = range
                          setSelection((current) => ({ ...current, [section.id]: range }))
                        }}
                        onChange={(event) => editText(section.id, event.target.value)}
                      />
                      {hasSelection && (
                        <p className="canvas-selection-note" role="status">Selected excerpt · {selected.end - selected.start} characters</p>
                      )}
                      {sectionSources(section, doc.sources).length > 0 && (
                        <details className="canvas-provenance">
                          <summary>Information sources · {sectionSources(section, doc.sources).length}</summary>
                          <ol>
                            {section.text.split("\n").slice(0, 200).map((line, index) => (
                              <li key={`${section.id}-${index}`}>
                                <span>{line.trim() || "Blank line"}</span>
                                <small>{doc.sources[section.origins[index] ?? -1] || "Unknown source"}</small>
                              </li>
                            ))}
                            {section.text.split("\n").length > 200 && <li><span>More lines omitted</span><small>Open the PDF preview</small></li>}
                          </ol>
                        </details>
                      )}
                      {proposal?.target.sectionId === section.id && (
                        <div className="canvas-proposal" aria-label="Suggested changes">
                          <div className="canvas-proposal-summary">
                            <div><strong>Suggested edit</strong><p>{proposal.assessment}</p></div>
                            {proposal.question && <p className="canvas-evidence-question">Evidence to consider: {proposal.question}</p>}
                            {proposal.alternative && <details><summary>Alternative wording</summary><p>{proposal.alternative}</p></details>}
                            {proposal.memory && <Button size="sm" variant="outline" disabled={saving} onClick={() => void keepMemory(proposal.memory!)}>Save evidence to knowledge</Button>}
                          </div>
                          <Changes
                            current={proposal.target.text}
                            next={proposal.draft}
                            choices={choices}
                            decide={decide}
                          />
                          <div className="canvas-proposal-actions">
                            <Button size="sm" variant="ghost" onClick={() => { setProposal(undefined); setChoices({}) }}>Reject all changes</Button>
                            <Button size="sm" onClick={applyProposal}>Apply accepted changes</Button>
                          </div>
                        </div>
                      )}
                    </section>
                  )
                })}
              </div>
            ) : (
              <div className="canvas-letter-editor">
                {!letter && <p>Generate a starting point from your resume and target role.</p>}
                {!letter && <Button variant="outline" disabled={!!busy} onClick={() => void generateLetter()}><Sparkles /> Generate cover letter</Button>}
                {letter && <textarea aria-label="Cover letter" className="canvas-section-input" value={letter} maxLength={40_000} disabled={!!busy} onChange={(event) => { setLetter(event.target.value); setDoc((current) => ({ ...current, letter: event.target.value })) }} />}
              </div>
            )}
          </section>

          {tab === "Resume" && (
            <section className="canvas-pagination" aria-label="PDF page breaks">
              <div className="canvas-section-heading">
                <h2>PDF page breaks</h2>
                <span role="status">{layoutBusy ? "Updating layout…" : pageStarts.length ? `${pageStarts.length} ${pageStarts.length === 1 ? "page" : "pages"}` : "Layout unavailable"}</span>
              </div>
              {pageBreaks.length ? (
                <ol>{pageBreaks.map((item) => <li key={item.page}><strong>Page {item.page} starts here</strong><span>{item.line}</span></li>)}</ol>
              ) : (
                <p>{pageStarts.length ? "The resume fits on one page." : "Page layout appears after the document is rendered."}</p>
              )}
            </section>
          )}
          {busy && <p role="status" className="canvas-busy">{busy}…</p>}
        </main>

        <aside className="canvas-sidebar">
          {!hasJob ? (
            <section>
              <h2>ATS alignment</h2>
              <p>Add a target job description in Studio to compare requirements, score coverage and show evidence sources.</p>
            </section>
          ) : scoreFailed ? (
            <section role="status"><h2>Score unavailable</h2><p>Edit the resume or retry after checking the job description.</p></section>
          ) : (
            <Report report={report} original={initial} update={updateRequirements} add={(value) => addEvidence(value)} working={!!busy || scoreBusy} />
          )}
          {evidenceNotes.length > 0 && (
            <section className="canvas-memory">
              <h2>Evidence to strengthen the draft</h2>
              <p>These saved experiences can add concrete proof to the resume.</p>
              {evidenceNotes.slice(0, 6).map((note) => (
                <article key={note.id}>
                  <div><small>{kinds[note.kind]} · {note.source}</small><p>{note.text}</p></div>
                  <Button size="sm" variant="outline" onClick={() => addEvidence(note.text, `Knowledge · ${kinds[note.kind]}`, note.kind === "project" ? (report.lang === "pt" ? "Projetos" : "Projects") : note.kind === "achievement" ? (report.lang === "pt" ? "Experiência" : "Experience") : undefined)}>Add evidence</Button>
                </article>
              ))}
            </section>
          )}
          {undo && <p className="canvas-save-status" role="status">Unsaved edits · save a version to restore this draft later.</p>}
          {source && <p className="canvas-origin-label">Started from {source}</p>}
        </aside>
      </div>
    </div>
  )
}
