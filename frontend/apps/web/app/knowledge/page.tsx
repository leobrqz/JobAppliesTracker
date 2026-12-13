"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import {
  BookOpen,
  BrainCircuit,
  Check,
  CircleAlert,
  FileText,
  FileUp,
  LockKeyhole,
  MessagesSquare,
  Pencil,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@workspace/ui/components/dialog"
import { Input } from "@workspace/ui/components/input"
import { toast } from "sonner"
import {
  importNotes,
  memory,
  memoryKinds,
  memoryScopes,
  type DuplicateGroup,
  type MemoryConflict,
  type MemoryDraft,
  type MemoryKind,
  type MemoryNote,
  type MemoryScope,
  type MemoryStatus,
  type MemorySuggestion,
} from "@/services/memory.service"
import { PageHeader } from "../PageHeader"
import "./knowledge.css"

const empty: MemoryDraft = { text: "", kind: "achievement", scope: "chat" }
const scopeIcons = { private: LockKeyhole, chat: MessagesSquare, resume: FileText }
type Editor = { row?: MemoryNote; note: MemoryDraft; remove?: boolean; lines?: string[] }
type SuggestionChoice = { kind: MemoryKind; scope: MemoryScope }
type QualityNote = { id: number; text: string; kind: MemoryKind; scope: MemoryScope; version: number }

function NoteFields({ note, update }: { note: MemoryDraft; update: (note: MemoryDraft) => void }) {
  return (
    <div className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
      <label className="grid gap-1.5">
        Category
        <select value={note.kind} onChange={(event) => update({ ...note, kind: event.target.value as MemoryKind })}>
          {Object.entries(memoryKinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>
      <label className="grid gap-1.5">
        Use in
        <select value={note.scope} onChange={(event) => update({ ...note, scope: event.target.value as MemoryScope })}>
          {Object.entries(memoryScopes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>
    </div>
  )
}

function NoteBody({ note }: { note: Pick<MemoryNote, "text" | "kind" | "scope" | "source" | "updated_at" | "indexed"> }) {
  const Icon = scopeIcons[note.scope]
  const updated = note.updated_at ? new Date(note.updated_at).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : ""
  return (
    <>
      <p className="my-2 leading-relaxed wrap-anywhere whitespace-pre-wrap">{note.text}</p>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5"><Icon size={13} />{memoryScopes[note.scope]}</span>
        <span className="capitalize">{note.source.replaceAll("_", " ")}{updated ? ` · ${updated}` : ""}</span>
        {note.indexed && <span className="flex items-center gap-1 text-primary"><BrainCircuit size={13} />Indexed with OpenAI</span>}
      </div>
    </>
  )
}

export default function Knowledge() {
  const [rows, setRows] = useState<MemoryNote[]>()
  const [status, setStatus] = useState<MemoryStatus>()
  const [query, setQuery] = useState("")
  const [kindFilter, setKindFilter] = useState("")
  const [scopeFilter, setScopeFilter] = useState("")
  const [edit, setEdit] = useState<Editor>()
  const [busy, setBusy] = useState(false)
  const [busyItem, setBusyItem] = useState<number>()
  const [error, setError] = useState("")
  const [searchUsedSemantic, setSearchUsedSemantic] = useState(false)
  const [tab, setTab] = useState<"notes" | "suggestions" | "review">("notes")
  const [selected, select] = useState<number[]>([])
  const [suggestions, setSuggestions] = useState<MemorySuggestion[]>()
  const [suggestionChoices, setSuggestionChoices] = useState<Record<number, SuggestionChoice>>({})
  const [duplicates, setDuplicates] = useState<DuplicateGroup[]>()
  const [conflicts, setConflicts] = useState<MemoryConflict[]>()
  const [reviewBusy, setReviewBusy] = useState(false)
  const [suggestionBusy, setSuggestionBusy] = useState(false)
  const file = useRef<HTMLInputElement>(null)

  const loadNotes = useCallback(async (signal?: AbortSignal) => {
    const semantic = !!status?.semantic && !!query.trim()
    const result = semantic
      ? await memory.search(query.trim(), true, signal)
      : await memory.notes(query.trim(), signal)
    if (signal?.aborted) return
    if (!result.data) {
      setError(result.error)
      return
    }
    if ("items" in result.data) {
      setRows(result.data.items)
      setSearchUsedSemantic(result.data.semantic)
    } else {
      setRows(result.data)
      setSearchUsedSemantic(false)
    }
    setError("")
  }, [query, status?.semantic])

  const loadStatus = useCallback(async (signal?: AbortSignal) => {
    const result = await memory.status(signal)
    if (signal?.aborted) return
    if (result.data) setStatus(result.data)
    else setError(result.error)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void loadStatus(controller.signal)
    return () => controller.abort()
  }, [loadStatus])

  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(() => void loadNotes(controller.signal), query ? 180 : 0)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [loadNotes, query])

  async function read(input: File) {
    if (input.size > 250000) return toast.error("Choose a Markdown or text file under 250 KB.")
    try {
      const lines = (await input.text())
        .replace(/\r/g, "")
        .split(/\n(?=\s*[-*\u2022]\s)|\n\s*\n/)
        .map((line) => line.replace(/^#+[^\n]*(\n|$)/gm, "").trim().replace(/^[-*\u2022]\s+/, ""))
        .filter(Boolean)
      if (!lines.length || lines.length > 100 || lines.some((line) => line.length > 2500)) {
        return toast.error("Use up to 100 bullets or paragraphs, each under 2,500 characters.")
      }
      select([])
      setEdit({ note: { ...empty, scope: "private", kind: "background" }, lines })
    } catch {
      toast.error("Could not open file.")
    }
  }

  async function submit() {
    if (!edit || busy) return
    const { note, row, remove, lines } = edit
    setBusy(true)
    const result = lines
      ? await importNotes(selected.flatMap((index) => lines[index] ? [{ ...note, text: lines[index] }] : []))
      : remove && row
        ? await memory.remove(row)
        : row
          ? await memory.update(note, row)
          : await memory.create(note)
    setBusy(false)
    if (!result.data) {
      toast.error(result.error)
      return
    }
    toast.success(
      "added" in result.data
        ? `${result.data.added} imported · ${selected.length - result.data.added} duplicates`
        : remove ? "Note deleted" : "Note saved"
    )
    setEdit(undefined)
    setQuery("")
    setKindFilter("")
    setScopeFilter("")
    await Promise.all([loadNotes(), loadStatus()])
  }

  async function setSemantic(enabled: boolean) {
    if (!status) return
    setBusy(true)
    const result = await memory.setSemantic(enabled)
    setBusy(false)
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setStatus({ ...status, semantic: result.data.semantic })
    toast.success(enabled ? "Semantic search enabled" : "Using local keyword search")
  }

  async function indexToggle(row: MemoryNote) {
    setBusyItem(row.id)
    const result = row.indexed ? await memory.clearIndex(row.id) : await memory.indexNote(row.id)
    setBusyItem(undefined)
    if (!result.data) {
      toast.error(result.error)
      return
    }
    await Promise.all([loadNotes(), loadStatus()])
    toast.success(row.indexed ? "Removed from semantic search" : "Note indexed with OpenAI")
  }

  async function loadSuggestions() {
    setSuggestionBusy(true)
    const result = await memory.suggestions()
    setSuggestionBusy(false)
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setSuggestions(result.data)
    setSuggestionChoices((previous) => {
      const next = { ...previous }
      result.data.forEach((item) => {
        next[item.id] ??= { kind: item.kind, scope: item.scope }
      })
      return next
    })
  }

  async function reviewQuality() {
    setReviewBusy(true)
    const [duplicateResult, conflictResult] = await Promise.all([memory.duplicates(), memory.conflicts()])
    setReviewBusy(false)
    if (!duplicateResult.data || !conflictResult.data) {
      toast.error(duplicateResult.error || conflictResult.error)
      return
    }
    setDuplicates(duplicateResult.data)
    setConflicts(conflictResult.data)
  }

  async function acceptSuggestion(suggestion: MemorySuggestion) {
    const review = suggestionChoices[suggestion.id] ?? { kind: suggestion.kind, scope: suggestion.scope }
    setSuggestionBusy(true)
    const result = await memory.acceptSuggestion(suggestion.id, review)
    setSuggestionBusy(false)
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setSuggestions((previous) => previous?.filter((item) => item.id !== suggestion.id))
    await Promise.all([loadNotes(), loadStatus()])
    toast.success("Suggestion added to knowledge")
  }

  async function dismissSuggestion(id: number) {
    setSuggestionBusy(true)
    const result = await memory.dismissSuggestion(id)
    setSuggestionBusy(false)
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setSuggestions((previous) => previous?.filter((item) => item.id !== id))
  }

  async function editById(id: number) {
    const cached = rows?.find((row) => row.id === id)
    if (cached) {
      setEdit({ row: cached, note: { text: cached.text, kind: cached.kind, scope: cached.scope } })
      return
    }
    const result = await memory.notes()
    const row = result.data?.find((item) => item.id === id)
    if (row) setEdit({ row, note: { text: row.text, kind: row.kind, scope: row.scope } })
    else toast.error(result.error ?? "Note not found.")
  }

  const visible = rows?.filter((row) =>
    (!kindFilter || row.kind === kindFilter) &&
    (!scopeFilter || row.scope === scopeFilter)
  )

  return (
    <div className="knowledge">
      <PageHeader title="Knowledge">
        <input
          ref={file}
          hidden
          type="file"
          accept=".txt,.md,.markdown"
          onChange={(event) => {
            const input = event.target.files?.[0]
            if (input) void read(input)
            event.target.value = ""
          }}
        />
        <Button variant="outline" onClick={() => file.current?.click()}><FileUp />Import</Button>
        <Button onClick={() => setEdit({ note: empty })}><Plus />New note</Button>
      </PageHeader>

      <section className="memory-privacy mt-5" aria-label="Memory privacy controls">
        <div className="flex items-start gap-3">
          <ShieldCheck className="mt-0.5 shrink-0 text-primary" size={19} />
          <div className="min-w-0 flex-1">
            <h2 className="font-medium">Your memory stays under your control</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Private notes never enter AI prompts or semantic search. Shared notes are used only in the areas you choose.
            </p>
            <div className="mt-3 grid gap-2 text-xs text-muted-foreground sm:grid-cols-2">
              <p><strong className="text-foreground">Index a note:</strong> its text is sent to OpenAI to create a vector. You opt in one note at a time.</p>
              <p><strong className="text-foreground">Semantic search:</strong> when enabled, your query is sent to OpenAI and compared with notes you indexed. Turn it off for local keyword search.</p>
            </div>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t pt-3">
          <div className="text-xs text-muted-foreground">
            {status?.configured
              ? `${status.indexed} notes indexed · ${status.model}`
              : "OpenAI embeddings are not configured. Keyword search remains available."}
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              aria-label="Enable semantic search"
              checked={!!status?.semantic}
              disabled={!status?.configured || busy}
              onChange={(event) => void setSemantic(event.target.checked)}
            />
            Use semantic search
          </label>
        </div>
      </section>

      <div className="memory-tabs mt-6" role="tablist" aria-label="Knowledge tools">
        <button type="button" role="tab" aria-selected={tab === "notes"} onClick={() => setTab("notes")}>
          <BookOpen size={15} /> Notes
        </button>
        <button type="button" role="tab" aria-selected={tab === "suggestions"} onClick={() => setTab("suggestions")}>
          <Sparkles size={15} /> Suggestions
        </button>
        <button type="button" role="tab" aria-selected={tab === "review"} onClick={() => setTab("review")}>
          <CircleAlert size={15} /> Review
        </button>
      </div>

      {tab === "notes" && (
        <>
          <div className="mt-4 mb-4 flex flex-wrap items-center gap-2">
            <div className="relative min-w-36 flex-1">
              <Search size={15} className="absolute top-1/2 left-3 -translate-y-1/2 text-muted-foreground" />
              <Input aria-label="Search notes" className="pl-9" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search notes" />
            </div>
            <select aria-label="Filter category" value={kindFilter} onChange={(event) => setKindFilter(event.target.value)}>
              <option value="">All categories</option>
              {Object.entries(memoryKinds).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
            </select>
            <select aria-label="Filter access" value={scopeFilter} onChange={(event) => setScopeFilter(event.target.value)}>
              <option value="">All access</option>
              {Object.entries(memoryScopes).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
            </select>
          </div>
          {query.trim() && (
            <p className="mb-3 text-xs text-muted-foreground" role="status">
              {searchUsedSemantic ? "Semantic and keyword results" : "Keyword results"}
              {status?.semantic && !searchUsedSemantic ? " · semantic search unavailable, using local results" : ""}
            </p>
          )}
          {error ? (
            <p role="alert" className="text-sm text-destructive">{error} <Button variant="ghost" onClick={() => void loadNotes()}>Retry</Button></p>
          ) : !visible ? (
            <p role="status" className="text-sm text-muted-foreground">Loading…</p>
          ) : !visible.length ? (
            <div className="grid justify-items-center gap-3 rounded-xl border px-5 py-16 text-center">
              <BookOpen className="text-primary" size={28} />
              <h2 className="text-lg font-semibold tracking-tight">{rows?.length ? "No matching notes" : "What would help with your next opportunity?"}</h2>
              {!rows?.length && <p className="max-w-sm text-sm text-muted-foreground">Save work details, project impact and preferences. Choose exactly where each note can be used.</p>}
              {!rows?.length && <Button onClick={() => setEdit({ note: empty })}><Plus />Add a note</Button>}
            </div>
          ) : (
            <div className="divide-y border-y">
              {visible.map((row) => (
                <article key={row.id} className="memory-note px-1 py-5">
                  <div className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">{memoryKinds[row.kind]}</span>
                    <span className="ml-auto flex">
                      {row.scope !== "private" && (
                        <Button variant="ghost" size="icon" aria-label={row.indexed ? "Remove from semantic search" : "Index note for semantic search"} disabled={!status?.configured || busyItem === row.id} onClick={() => void indexToggle(row)}>
                          {busyItem === row.id ? <span className="memory-spinner" aria-label="Updating index" /> : row.indexed ? <BrainCircuit /> : <BrainCircuit />}
                        </Button>
                      )}
                      <Button variant="ghost" size="icon" aria-label="Edit note" onClick={() => setEdit({ note: { text: row.text, kind: row.kind, scope: row.scope }, row })}><Pencil /></Button>
                      <Button variant="ghost" size="icon" aria-label="Delete note" onClick={() => setEdit({ note: { text: row.text, kind: row.kind, scope: row.scope }, row, remove: true })}><Trash2 /></Button>
                    </span>
                  </div>
                  <NoteBody note={row} />
                  {row.scope === "private" && <p className="mt-2 text-xs text-muted-foreground">Private · excluded from AI and embeddings</p>}
                  {row.scope !== "private" && !row.indexed && (
                    <p className="mt-2 text-xs text-muted-foreground">Not indexed. Select the brain icon to opt this note into semantic search.</p>
                  )}
                </article>
              ))}
            </div>
          )}
        </>
      )}

      {tab === "suggestions" && (
        <section className="mt-5">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold">Review suggested memories</h2>
              <p className="mt-1 text-sm text-muted-foreground">Suggestions are generated locally from your profile and decisions. Nothing is saved until you accept it.</p>
            </div>
            <Button variant="outline" disabled={suggestionBusy} onClick={() => void loadSuggestions()}>
              {suggestionBusy ? "Finding…" : "Find suggestions"}
              <Sparkles />
            </Button>
          </div>
          {suggestions?.length ? (
            <div className="grid gap-3">
              {suggestions.map((item) => {
                const choice = suggestionChoices[item.id] ?? { kind: item.kind, scope: item.scope }
                return (
                  <article key={item.id} className="memory-review-card">
                    <p className="leading-relaxed wrap-anywhere">{item.text}</p>
                    <p className="mt-2 text-xs text-muted-foreground">From {item.origin} · {item.origin_type}</p>
                    <div className="mt-3 grid gap-3 sm:grid-cols-[1fr_1fr_auto_auto] sm:items-end">
                      <label className="grid gap-1 text-xs text-muted-foreground">Category
                        <select aria-label={`Category for suggestion ${item.id}`} value={choice.kind} onChange={(event) => setSuggestionChoices((previous) => ({ ...previous, [item.id]: { ...choice, kind: event.target.value as MemoryKind } }))}>
                          {Object.entries(memoryKinds).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
                        </select>
                      </label>
                      <label className="grid gap-1 text-xs text-muted-foreground">Use in
                        <select aria-label={`Scope for suggestion ${item.id}`} value={choice.scope} onChange={(event) => setSuggestionChoices((previous) => ({ ...previous, [item.id]: { ...choice, scope: event.target.value as MemoryScope } }))}>
                          {Object.entries(memoryScopes).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
                        </select>
                      </label>
                      <Button variant="ghost" disabled={suggestionBusy} onClick={() => void dismissSuggestion(item.id)}><X />Dismiss</Button>
                      <Button disabled={suggestionBusy} onClick={() => void acceptSuggestion(item)}><Check />Accept</Button>
                    </div>
                  </article>
                )
              })}
            </div>
          ) : suggestions ? (
            <p className="rounded-xl border p-6 text-sm text-muted-foreground">No pending suggestions. Check again after updating your profile or recording more outcomes.</p>
          ) : (
            <div className="rounded-xl border p-6 text-sm text-muted-foreground">Run a local review to find possible project facts, preferences and outcomes.</div>
          )}
        </section>
      )}

      {tab === "review" && (
        <section className="mt-5">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold">Duplicates and conflicts</h2>
              <p className="mt-1 text-sm text-muted-foreground">Review possible overlaps and contradictions. Notes are never merged or removed automatically.</p>
            </div>
            <Button variant="outline" disabled={reviewBusy} onClick={() => void reviewQuality()}>
              {reviewBusy ? "Checking…" : "Review notes"}
              <CircleAlert />
            </Button>
          </div>
          {duplicates === undefined || conflicts === undefined ? (
            <div className="rounded-xl border p-6 text-sm text-muted-foreground">Run a local check to look for repeated facts and conflicting figures or preferences.</div>
          ) : (
            <div className="grid gap-6">
              <section aria-labelledby="memory-duplicates">
                <h3 id="memory-duplicates" className="mb-2 font-medium">Possible duplicates <span className="text-muted-foreground">({duplicates.length})</span></h3>
                {duplicates.length ? duplicates.map((group, index) => (
                  <article key={index} className="memory-review-card mb-3">
                    {group.notes.map((note) => <QualityNoteRow key={note.id} note={note} review={() => void editById(note.id)} />)}
                  </article>
                )) : <p className="text-sm text-muted-foreground">No possible duplicates found.</p>}
              </section>
              <section aria-labelledby="memory-conflicts">
                <h3 id="memory-conflicts" className="mb-2 font-medium">Possible conflicts <span className="text-muted-foreground">({conflicts.length})</span></h3>
                {conflicts.length ? conflicts.map((group, index) => (
                  <article key={index} className="memory-review-card mb-3">
                    <p className="mb-3 flex items-start gap-2 text-sm text-amber-700 dark:text-amber-300"><CircleAlert size={16} className="mt-0.5 shrink-0" />{group.reason}</p>
                    {group.notes.map((note) => <QualityNoteRow key={note.id} note={note} review={() => void editById(note.id)} />)}
                  </article>
                )) : <p className="text-sm text-muted-foreground">No possible conflicts found.</p>}
              </section>
            </div>
          )}
        </section>
      )}

      {edit && (
        <Dialog open onOpenChange={(open) => { if (!open && !busy) setEdit(undefined) }}>
          <DialogContent className="note-dialog max-h-[90dvh] overflow-y-auto">
            <DialogHeader>
              <DialogTitle>{edit.remove ? "Delete note?" : edit.lines ? "Import notes" : edit.row ? "Edit note" : "New note"}</DialogTitle>
            </DialogHeader>
            {edit.remove ? (
              <div className="text-sm"><NoteBody note={edit.row!} /></div>
            ) : (
              <>
                {edit.lines ? (
                  <>
                    <div className="flex items-center justify-between text-sm">
                      {selected.length} selected
                      <Button type="button" variant="ghost" size="sm" onClick={() => select(selected.length === edit.lines!.length ? [] : edit.lines!.map((_, index) => index))}>
                        {selected.length === edit.lines.length ? "Clear" : "Select all"}
                      </Button>
                    </div>
                    <div className="max-h-[35dvh] divide-y overflow-auto">
                      {edit.lines.map((line, index) => (
                        <label key={index} className="flex cursor-pointer gap-3 py-3 text-sm">
                          <input className="mt-1 self-start accent-primary" type="checkbox" checked={selected.includes(index)} onChange={(event) => select(event.target.checked ? [...selected, index] : selected.filter((key) => key !== index))} />
                          <span className="wrap-anywhere whitespace-pre-wrap">{line}</span>
                        </label>
                      ))}
                    </div>
                  </>
                ) : (
                  <textarea aria-label="Note" autoFocus rows={6} maxLength={2500} placeholder="What did you do, and what changed?" value={edit.note.text} onChange={(event) => setEdit({ ...edit, note: { ...edit.note, text: event.target.value } })} />
                )}
                <NoteFields note={edit.note} update={(note) => setEdit({ ...edit, note })} />
                <p className="rounded-md bg-muted/60 p-3 text-xs text-muted-foreground">
                  {edit.note.scope === "private"
                    ? "Private notes are excluded from prompts, memory search and embeddings."
                    : edit.note.scope === "chat"
                      ? "Shared with the career assistant in chat. This note is not embedded unless you opt in below."
                      : "Available as evidence in Resume Studio. This note is not embedded unless you opt in below."}
                </p>
              </>
            )}
            <DialogFooter>
              <Button variant="outline" disabled={busy} onClick={() => setEdit(undefined)}>Cancel</Button>
              <Button variant={edit.remove ? "destructive" : "default"} disabled={busy || (edit.lines ? !selected.length : !edit.remove && !edit.note.text.trim())} onClick={() => void submit()}>
                {edit.remove ? "Delete" : edit.lines ? "Import selected" : "Save note"}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  )
}

function QualityNoteRow({ note, review }: { note: QualityNote; review: () => void }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b py-2 last:border-b-0">
      <div className="min-w-0">
        <p className="text-sm wrap-anywhere">{note.text}</p>
        <p className="mt-1 text-xs text-muted-foreground">{memoryKinds[note.kind]} · {memoryScopes[note.scope]}</p>
      </div>
      <Button variant="outline" size="sm" onClick={review}>Review</Button>
    </div>
  )
}
