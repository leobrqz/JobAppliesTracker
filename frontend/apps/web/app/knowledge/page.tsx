"use client"

import { useEffect, useRef, useState } from "react"
import {
  BookOpen,
  FileUp,
  LockKeyhole,
  MessagesSquare,
  Pencil,
  Plus,
  Search,
  Trash2,
  FileText,
} from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@workspace/ui/components/dialog"
import { Input } from "@workspace/ui/components/input"
import { toast } from "sonner"
import {
  assistant,
  kinds,
  scopes,
  saveNote,
  type Note,
  type Memory,
} from "@/services/assistant.service"
import { PageHeader } from "../PageHeader"
import "./knowledge.css"

const empty: Note = { text: "", kind: "achievement", scope: "chat" }
const icons = { private: LockKeyhole, chat: MessagesSquare, resume: FileText }

function NoteFields({ note, set }: { note: Note; set: (note: Note) => void }) {
  return (
    <div className="grid grid-cols-2 gap-3 text-sm">
      <label>
        Category
        <select
          value={note.kind}
          onChange={(e) =>
            set({ ...note, kind: e.target.value as Note["kind"] })
          }
        >
          {Object.entries(kinds).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Use in
        <select
          value={note.scope}
          onChange={(e) =>
            set({ ...note, scope: e.target.value as Note["scope"] })
          }
        >
          {Object.entries(scopes).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </label>
    </div>
  )
}

type Edit = { row?: Memory; note: Note; remove?: boolean; lines?: string[] }
export default function Knowledge() {
  const [rows, setRows] = useState<Memory[]>()
  const [query, search] = useState("")
  const [filter, setFilter] = useState("")
  const [edit, setEdit] = useState<Edit>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [selected, select] = useState<number[]>([])
  const file = useRef<HTMLInputElement>(null)
  function load(signal?: AbortSignal) {
    return assistant<Memory[]>("notes", undefined, "GET", signal).then(
      (result) => {
        if (signal?.aborted) return
        setError(result.error ?? "")
        if (result.data) setRows(result.data)
      }
    )
  }
  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [])
  async function read(input: File) {
    if (input.size > 250000)
      return toast.error("Choose a Markdown or text file under 250 KB.")
    try {
      const lines = (await input.text())
        .replace(/\r/g, "")
        .split(/\n(?=\s*[-*•]\s)|\n\s*\n/)
        .map((s) =>
          s
            .replace(/^#+[^\n]*(\n|$)/gm, "")
            .trim()
            .replace(/^[-*•]\s+/, "")
        )
        .filter(Boolean)
      if (
        !lines.length ||
        lines.length > 100 ||
        lines.some((line) => line.length > 2500)
      )
        return toast.error(
          "Use up to 100 bullets or paragraphs, each under 2,500 characters."
        )
      select([])
      setEdit({
        note: { ...empty, scope: "private", kind: "background" },
        lines,
      })
    } catch {
      toast.error("Could not open file.")
    }
  }
  async function submit() {
    if (!edit || busy) return
    const { note, row, remove, lines } = edit
    setBusy(true)
    const result = lines
      ? await assistant<{ added: number }>("import", {
          notes: selected.map((i) => ({ ...note, text: lines[i] })),
        })
      : remove && row
        ? await assistant<{ deleted: number }>(
            "notes/" + row.id + "?version=" + row.version,
            undefined,
            "DELETE"
          )
        : await saveNote(note, row)
    setBusy(false)
    if (!result.data) {
      toast.error(result.error)
      return
    }
    toast.success(
      "added" in result.data
        ? result.data.added +
            " imported · " +
            (selected.length - result.data.added) +
            " duplicates"
        : remove
          ? "Note deleted"
          : "Note saved"
    )
    setEdit(undefined)
    search("")
    setFilter("")
    await load()
  }
  const visible = rows?.filter(
    (r) =>
      (!filter || r.kind === filter) &&
      r.text.toLowerCase().includes(query.trim().toLowerCase())
  )
  return (
    <div className="knowledge">
      <PageHeader title="Knowledge">
        <input
          ref={file}
          hidden
          type="file"
          accept=".txt,.md,.markdown"
          onChange={(e) => {
            const input = e.target.files?.[0]
            if (input) void read(input)
            e.target.value = ""
          }}
        />
        <Button variant="outline" onClick={() => file.current?.click()}>
          <FileUp />
          Import
        </Button>
        <Button onClick={() => setEdit({ note: empty })}>
          <Plus />
          New note
        </Button>
      </PageHeader>
      <div className="mt-6 mb-4 flex flex-wrap items-center gap-2">
        <div className="relative min-w-36 flex-1">
          <Search
            size={15}
            className="absolute top-1/2 left-3 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            aria-label="Search notes"
            className="pl-9"
            value={query}
            onChange={(e) => search(e.target.value)}
            placeholder="Search notes"
          />
        </div>
        <select
          aria-label="Filter category"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        >
          <option value="">All categories</option>
          {Object.entries(kinds).map(([key, v]) => (
            <option value={key} key={key}>
              {v}
            </option>
          ))}
        </select>
      </div>
      {error ? (
        <p role="alert">
          {error}{" "}
          <Button variant="ghost" onClick={() => load()}>
            Retry
          </Button>
        </p>
      ) : !visible ? (
        <p role="status">Loading…</p>
      ) : !visible.length ? (
        <div className="grid justify-items-center gap-3 rounded-xl border px-5 py-20 text-center">
          <BookOpen className="text-primary" size={28} />
          <h2 className="text-lg font-semibold tracking-tight">
            {rows?.length
              ? "No matching notes"
              : "What’s missing from your resume?"}
          </h2>
          {!rows?.length && (
            <p className="max-w-sm text-sm text-muted-foreground">
              Keep the details behind a project, the impact of your work or how
              you like to write.
            </p>
          )}
        </div>
      ) : (
        <div className="divide-y border-y">
          {visible.map((row) => {
            const Icon = icons[row.scope]
            const note = { text: row.text, kind: row.kind, scope: row.scope }
            return (
              <article key={row.id} className="px-1 py-5">
                <div className="flex items-center gap-3 text-xs text-muted-foreground">
                  <span className="font-medium text-foreground">
                    {kinds[row.kind]}
                  </span>
                  <span className="flex items-center gap-1.5">
                    <Icon size={13} />
                    {scopes[row.scope]}
                  </span>
                  <div className="ml-auto flex">
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label="Edit note"
                      onClick={() => setEdit({ note, row })}
                    >
                      <Pencil />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label="Delete note"
                      onClick={() => setEdit({ note, row, remove: true })}
                    >
                      <Trash2 />
                    </Button>
                  </div>
                </div>
                <p className="my-2 leading-relaxed wrap-anywhere whitespace-pre-wrap">
                  {row.text}
                </p>
                <small className="text-muted-foreground capitalize">
                  {row.source} ·{" "}
                  {new Date(row.updated_at + "Z").toLocaleDateString(
                    undefined,
                    { month: "short", day: "numeric", year: "numeric" }
                  )}
                </small>
              </article>
            )
          })}
        </div>
      )}
      {edit && (
        <Dialog
          open
          onOpenChange={(open) => {
            if (!open && !busy) setEdit(undefined)
          }}
        >
          <DialogContent className="note-dialog">
            <DialogHeader>
              <DialogTitle>
                {edit.remove
                  ? "Delete note?"
                  : edit.lines
                    ? "Import notes"
                    : edit.row
                      ? "Edit note"
                      : "New note"}
              </DialogTitle>
            </DialogHeader>
            {edit.remove ? (
              <p className="text-sm wrap-anywhere">{edit.note.text}</p>
            ) : (
              <>
                {edit.lines ? (
                  <>
                    <div className="flex items-center justify-between text-sm">
                      {selected.length} selected
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() =>
                          select(
                            selected.length === edit.lines!.length
                              ? []
                              : edit.lines!.map((_, i) => i)
                          )
                        }
                      >
                        {selected.length === edit.lines.length
                          ? "Clear"
                          : "Select all"}
                      </Button>
                    </div>
                    <div className="max-h-[35dvh] divide-y overflow-auto">
                      {edit.lines.map((line, i) => (
                        <label
                          key={i}
                          className="flex cursor-pointer gap-3 py-3 text-sm"
                        >
                          <input
                            className="mt-1 self-start accent-primary"
                            type="checkbox"
                            checked={selected.includes(i)}
                            onChange={(e) =>
                              select(
                                e.target.checked
                                  ? [...selected, i]
                                  : selected.filter((key) => key !== i)
                              )
                            }
                          />
                          <span className="wrap-anywhere whitespace-pre-wrap">
                            {line}
                          </span>
                        </label>
                      ))}
                    </div>
                  </>
                ) : (
                  <textarea
                    aria-label="Note"
                    autoFocus
                    rows={6}
                    maxLength={2500}
                    placeholder="What did you do, and what changed?"
                    value={edit.note.text}
                    onChange={(e) =>
                      setEdit({
                        ...edit,
                        note: { ...edit.note, text: e.target.value },
                      })
                    }
                  />
                )}
                <NoteFields
                  note={edit.note}
                  set={(note) => setEdit({ ...edit, note })}
                />
                <p className="text-xs text-muted-foreground">
                  {
                    {
                      private: "Excluded from AI prompts.",
                      chat: "Shared with the model you use in chat.",
                      resume: "Available in chat and when you review a resume.",
                    }[edit.note.scope]
                  }
                </p>
              </>
            )}
            <DialogFooter>
              <Button
                variant="outline"
                disabled={busy}
                onClick={() => setEdit(undefined)}
              >
                Cancel
              </Button>
              <Button
                variant={edit.remove ? "destructive" : "default"}
                disabled={
                  busy ||
                  (edit.lines ? !selected.length : !edit.note.text.trim())
                }
                onClick={submit}
              >
                {edit.remove
                  ? "Delete"
                  : edit.lines
                    ? "Import selected"
                    : "Save note"}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  )
}
