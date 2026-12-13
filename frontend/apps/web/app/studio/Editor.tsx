import { useEffect, useState } from "react"
import {
  ArrowLeft,
  Download,
  Eye,
  FilePenLine,
  Paperclip,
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
import { SaveResume } from "./SaveResume"
import {
  studio,
  exportResume,
  type Inputs,
  type EditorialReview,
  type ModelChoice,
  type Review,
  type Term,
} from "@/services/studio.service"
import { Report } from "./Report"
import { ProviderDialog } from "./ProviderDialog"
import { kinds, saveNote, type Memory } from "@/services/assistant.service"
import { CanvasEditor } from "./CanvasEditor"
import type { Snapshot } from "./canvas"

export type EditorProps = {
  original: Inputs
  initial: Review
  jobId: number
  back: (work?: Snapshot) => void
  opened?: Snapshot
  source?: string
}

type ReviewProps = {
  original: Inputs
  initial: Review
  jobId: number
  back: () => void
}
type Tab = "Original" | "Draft" | "Cover letter"

function ReviewEditor({ original, initial, jobId, back }: ReviewProps) {
  const [baseline, setBaseline] = useState(initial)
  const [report, setReport] = useState(initial)
  const [draft, setDraft] = useState<string>()
  const [letter, setLetter] = useState("")
  const [tab, setTab] = useState<Tab>("Original")
  const [template, setTemplate] = useState("modern")
  const [format, setFormat] = useState("pdf")
  const [busy, setBusy] = useState("")
  const [undo, setUndo] = useState<string>()
  const [rescoring, setRescoring] = useState(false)
  const [failed, setFailed] = useState(false)
  const [terms, setTerms] = useState<Term[]>()
  const [preview, setPreview] = useState("")
  const [proposal, setProposal] = useState<EditorialReview>()
  const [choosing, setChoosing] = useState(false)
  const [libraryOpen, setLibraryOpen] = useState(false)
  const [instructions, setInstructions] = useState("")
  const [notes, setNotes] = useState<Memory[]>([])
  const [included, setIncluded] = useState<number[]>([])
  const [saving, setSaving] = useState(false)
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview)
    },
    [preview]
  )
  const isLetter = tab === "Cover letter"
  const text = isLetter
    ? letter
    : tab === "Original"
      ? original.cv
      : (draft ?? "")
  const current = tab === "Original" ? baseline : report
  useEffect(() => {
    if (draft === undefined) return
    if (!draft.trim()) {
      setFailed(true)
      setRescoring(false)
      return
    }
    const controller = new AbortController()
    setRescoring(true)
    const timer = setTimeout(async () => {
      const result = await studio<Review>(
        "review",
        { ...original, cv: draft, terms },
        controller.signal
      )
      if (controller.signal.aborted) return
      if (result.data) setReport(result.data)
      setFailed(!result.data)
      setRescoring(false)
    }, 350)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [draft, original, terms])
  async function update(next: Term[]) {
    setBusy("Recalculating")
    const result = await studio<Review>("review", { ...original, terms: next })
    setBusy("")
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setBaseline(result.data)
    setTerms(next)
  }
  async function generate(extra = "", openLetter = false) {
    setBusy("Preparing draft")
    const result = await studio<{ draft: string; letter: string }>("draft", {
      ...original,
      terms,
      extra,
    })
    setBusy("")
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setDraft(result.data.draft)
    setLetter(result.data.letter)
    setTab(openLetter ? "Cover letter" : "Draft")
  }
  function add(text: string) {
    if (draft === undefined) {
      void generate(text)
      return
    }
    const title = baseline.lang === "pt" ? "Destaques" : "Highlights"
    setUndo(draft)
    setDraft(
      draft.trimEnd() +
        (draft.includes("\n" + title + "\n") ? "\n" : "\n\n" + title + "\n") +
        "• " +
        text
    )
    setTab("Draft")
    toast.success("Added to draft")
  }
  async function chooseContext() {
    setBusy("Finding relevant notes")
    const result = await studio<Memory[]>("context", original)
    setBusy("")
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setNotes(result.data)
    setIncluded(result.data.slice(0, 8).map((n) => n.id))
    setChoosing(true)
  }
  async function rewrite(choice: ModelChoice) {
    setChoosing(false)
    setBusy(choice.provider === "codex" ? "Reviewing with Codex" : "Rewriting")
    const result = await studio<EditorialReview>("rewrite", {
      ...original,
      terms,
      cv: proposal?.draft ?? draft,
      notes: notes
        .filter((n) => included.includes(n.id))
        .map(({ id, version }) => ({ id, version })),
      suggest: true,
      instructions,
      ...choice,
    })
    setBusy("")
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setProposal(result.data)
  }
  async function save(mode: "attach" | "download" | "preview") {
    setBusy("Exporting")
    try {
      const label = [
        isLetter ? "Cover letter" : "Resume",
        original.role,
        original.company,
      ]
        .filter(Boolean)
        .join(" - ")
        .replace(/[\\/:*?"<>|]/g, "-")
        .slice(0, 145)
      const file = await exportResume(
        text,
        template,
        mode === "preview" ? "pdf" : format,
        label
      )
      if (mode === "preview") {
        setPreview(URL.createObjectURL(file))
      } else if (mode === "download") {
        const link = document.createElement("a")
        link.href = URL.createObjectURL(file)
        link.download = file.name
        link.click()
        setTimeout(() => URL.revokeObjectURL(link.href), 30000)
      } else if (mode === "attach") {
        const result = await uploadApplicationDocument(jobId, {
          file,
          name: file.name,
          document_type: isLetter ? "cover_letter" : "resume",
        })
        if (result.error) throw new Error(result.error)
        toast.success("Attached to application")
      }
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Export failed")
    } finally {
      setBusy("")
    }
  }
  const locked = !!busy
  return (
    <div className="studio">
      <PageHeader
        title={original.role || "Resume analysis"}
        subtitle={original.company}
      >
        <Button
          variant="outline"
          disabled={locked}
          onClick={() => {
            if (
              draft === undefined ||
              window.confirm(
                "Discard this draft and return to the original inputs?"
              )
            )
              back()
          }}
        >
          <ArrowLeft />
          Edit inputs
        </Button>
        {draft === undefined && (
          <Button disabled={locked} onClick={() => generate()}>
            <FilePenLine />
            Tailor resume
          </Button>
        )}
      </PageHeader>
      {libraryOpen && (
        <SaveResume
          name={["Resume", original.role, original.company]
            .filter(Boolean)
            .join(" - ")
            .slice(0, 145)}
          cv={text}
          template={template}
          format={format}
          jobId={jobId}
          close={() => setLibraryOpen(false)}
        />
      )}
      {choosing && (
        <ProviderDialog
          providers={baseline.providers}
          onClose={() => setChoosing(false)}
          send={rewrite}
        >
          <label className="grid gap-1.5 text-sm font-medium">
            {proposal ? "Changes to the proposed resume" : "Requested changes"}
            <textarea
              autoFocus={!!proposal}
              className="font-normal"
              maxLength={2000}
              value={instructions}
              rows={3}
              onChange={(e) => setInstructions(e.target.value)}
              placeholder="Shorten the summary and lead with the SQL project…"
            />
          </label>
          {notes.length > 0 && (
            <details className="rounded-lg border p-3 text-sm">
              <summary className="cursor-pointer font-medium">
                Knowledge · {included.length} of {notes.length} notes
              </summary>
              <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
                Choose up to 8
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    setIncluded(
                      included.length ? [] : notes.slice(0, 8).map((n) => n.id)
                    )
                  }
                >
                  {included.length ? "Clear" : "Select top notes"}
                </Button>
              </div>
              <div className="max-h-52 divide-y overflow-auto">
                {notes.map((n) => (
                  <label key={n.id} className="flex cursor-pointer gap-3 py-3">
                    <input
                      type="checkbox"
                      className="self-start accent-primary"
                      checked={included.includes(n.id)}
                      disabled={
                        included.length >= 8 && !included.includes(n.id)
                      }
                      onChange={(e) =>
                        setIncluded(
                          e.target.checked
                            ? [...included, n.id]
                            : included.filter((id) => id !== n.id)
                        )
                      }
                    />
                    <span className="wrap-anywhere whitespace-pre-wrap">
                      <span className="mb-1 block text-xs text-muted-foreground">
                        {kinds[n.kind]}
                      </span>
                      {n.text}
                    </span>
                  </label>
                ))}
              </div>
            </details>
          )}
        </ProviderDialog>
      )}
      <Dialog
        open={!!proposal && !choosing && !busy}
        onOpenChange={(open) => {
          if (!open) setProposal(undefined)
        }}
      >
        <DialogContent className="studio max-h-[90dvh] overflow-y-auto sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>Review rewrite</DialogTitle>
          </DialogHeader>
          {proposal && (
            <>
              <div className="grid gap-3 text-sm leading-relaxed wrap-anywhere">
                <div>{proposal.assessment}</div>
                {proposal.question && <strong>{proposal.question}</strong>}
                {proposal.memory !== undefined && (
                  <div className="rounded-lg border p-3">
                    <label className="grid gap-2 text-sm font-medium">
                      Remember for future resumes
                      <textarea
                        className="font-normal"
                        rows={2}
                        maxLength={2500}
                        value={proposal.memory}
                        onChange={(e) =>
                          setProposal({ ...proposal, memory: e.target.value })
                        }
                      />
                    </label>
                    <Button
                      className="mt-2"
                      size="sm"
                      variant="outline"
                      disabled={saving || !proposal.memory.trim()}
                      onClick={async () => {
                        if (!proposal.memory) return
                        setSaving(true)
                        const result = await saveNote(
                          {
                            kind: "achievement",
                            scope: "resume",
                            text: proposal.memory,
                          },
                          undefined,
                          "studio"
                        )
                        setSaving(false)
                        if (!result.data) {
                          toast.error(result.error)
                          return
                        }
                        toast.success("Saved to knowledge")
                        setProposal((current) =>
                          current
                            ? { ...current, memory: undefined }
                            : undefined
                        )
                      }}
                    >
                      Save to knowledge
                    </Button>
                  </div>
                )}
                {proposal.alternative && (
                  <div className="border-l-2 border-primary pl-3">
                    <div className="mb-1 text-xs font-medium text-muted-foreground">
                      Possible impact · verify before using
                    </div>
                    {proposal.alternative}
                  </div>
                )}
              </div>
              <details>
                <summary className="cursor-pointer">Current draft</summary>
                <div className="mt-2 text-sm wrap-anywhere whitespace-pre-wrap">
                  {draft}
                </div>
              </details>
              <label className="grid gap-2 font-medium">
                Proposed resume
                <textarea
                  className="font-normal"
                  rows={12}
                  value={proposal.draft}
                  maxLength={40000}
                  onChange={(e) =>
                    setProposal({ ...proposal, draft: e.target.value })
                  }
                />
              </label>
              <div className="flex flex-wrap justify-end gap-2">
                <Button
                  variant="outline"
                  onClick={() => setProposal(undefined)}
                >
                  Keep current
                </Button>
                <Button
                  variant="outline"
                  disabled={!proposal.draft.trim() || saving}
                  onClick={() => {
                    setInstructions("")
                    setChoosing(true)
                  }}
                >
                  Request changes
                </Button>
                <Button
                  disabled={!proposal.draft.trim()}
                  onClick={() => {
                    setUndo(draft)
                    setDraft(proposal.draft)
                    setInstructions("")
                    setProposal(undefined)
                  }}
                >
                  Apply rewrite
                </Button>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
      <Dialog
        open={!!preview}
        onOpenChange={(open) => {
          if (!open) setPreview("")
        }}
      >
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>PDF preview</DialogTitle>
          </DialogHeader>
          {preview && (
            <iframe
              className="h-[72dvh] w-full rounded-lg"
              title="PDF preview"
              src={preview + "#toolbar=0&view=FitH"}
            />
          )}
          <a
            className="text-sm underline"
            href={preview}
            target="_blank"
            rel="noreferrer"
          >
            Open PDF in a new tab
          </a>
        </DialogContent>
      </Dialog>
      <div className="studio-review">
        <section className="document">
          <div className="doc-controls">
            <div className="doc-tabs">
              {(["Original", "Draft", "Cover letter"] as const).map((name) => (
                <button
                  disabled={locked}
                  key={name}
                  aria-pressed={tab === name}
                  onClick={() => {
                    if (draft === undefined && name !== "Original")
                      void generate("", name === "Cover letter")
                    else setTab(name)
                  }}
                >
                  {name}
                </button>
              ))}
            </div>
            <select
              value={template}
              aria-label="Template"
              onChange={(e) => setTemplate(e.target.value)}
            >
              <option value="modern">Modern</option>
              <option value="classic">Classic</option>
            </select>
          </div>
          {tab === "Draft" && (
            <div className="flex flex-wrap items-center gap-2">
              <span
                className="mr-auto text-xs text-muted-foreground"
                role="status"
              >
                {rescoring
                  ? "Updating score…"
                  : failed
                    ? "Score unavailable"
                    : ""}
              </span>
              {undo !== undefined && (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={locked}
                  onClick={() => {
                    setDraft(undo)
                    setUndo(undefined)
                  }}
                >
                  <Undo2 />
                  Undo change
                </Button>
              )}
              <Button
                disabled={locked || !draft?.trim()}
                size="sm"
                variant="outline"
                onClick={chooseContext}
              >
                Review &amp; rewrite
              </Button>
            </div>
          )}
          <textarea
            key={tab}
            className={"paper " + template}
            aria-label={tab}
            readOnly={tab === "Original" || locked}
            value={text}
            maxLength={40000}
            onChange={(e) =>
              isLetter ? setLetter(e.target.value) : setDraft(e.target.value)
            }
          />
          <div className="studio-footer">
            <Button
              size="icon"
              title="Preview PDF"
              aria-label="Preview PDF"
              disabled={locked || !text.trim()}
              variant="outline"
              onClick={() => save("preview")}
            >
              <Eye />
            </Button>
            {jobId > 0 && (
              <Button
                disabled={locked || !text.trim()}
                variant="outline"
                onClick={() => save("attach")}
              >
                <Paperclip />
                Attach to job
              </Button>
            )}
            {!isLetter && (
              <Button
                disabled={locked || !text.trim()}
                variant="outline"
                onClick={() => setLibraryOpen(true)}
              >
                Save to profile
              </Button>
            )}
            <div className="ml-auto flex gap-2">
              <select
                aria-label="Export format"
                value={format}
                onChange={(e) => setFormat(e.target.value)}
              >
                <option value="pdf">PDF</option>
                <option value="docx">DOCX</option>
              </select>
              <Button
                disabled={locked || !text.trim()}
                onClick={() => save("download")}
              >
                <Download />
                Download
              </Button>
            </div>
          </div>
          {busy && <p role="status">{busy}…</p>}
        </section>
        {isLetter ? (
          <section className="self-start">
            <h2>Cover letter</h2>
            <p>
              Review the examples from your resume and add what drew you to this
              role.
            </p>
            <Button variant="outline" onClick={() => setTab("Draft")}>
              Back to draft
            </Button>
          </section>
        ) : failed && tab === "Draft" ? (
          <section className="self-start">
            <h2>Score unavailable</h2>
            <p>Edit the draft to recalculate.</p>
          </section>
        ) : (
          <Report
            report={current}
            original={baseline}
            update={update}
            add={add}
            working={locked || rescoring}
          />
        )}
      </div>
    </div>
  )
}

export function Editor(props: EditorProps) {
  if (props.opened) {
    return (
      <CanvasEditor
        snapshot={props.opened}
        initial={props.initial}
        back={props.back}
        source={props.source ?? "Your resume"}
      />
    )
  }
  return (
    <ReviewEditor
      original={props.original}
      initial={props.initial}
      jobId={props.jobId}
      back={() => props.back()}
    />
  )
}
