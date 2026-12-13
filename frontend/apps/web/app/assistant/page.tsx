"use client"

import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import {
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  BookmarkPlus,
  BriefcaseBusiness,
  Check,
  ChevronDown,
  FileText,
  ChartNoAxesColumn,
  X,
  History,
  LoaderCircle,
  MessageSquare,
  SquarePen,
  Trash2,
  UserRoundPen,
} from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@workspace/ui/components/dialog"
import { toast } from "sonner"
import {
  assistant,
  actions,
  scopes,
  kinds,
  type Note,
  type Threads,
  type Turn,
} from "@/services/assistant.service"
import type { ModelChoice } from "@/services/studio.service"
import { ProviderDialog } from "../studio/ProviderDialog"
import { usePreference } from "@/hooks/usePreference"
import { downloadResume } from "@/services/resumes.service"
import "../studio/studio.css"
import "./assistant.css"

const starters = [
  [
    BriefcaseBusiness,
    "Review my saved jobs",
    "Which saved jobs fit my experience best?",
  ],
  [BookmarkPlus, "Save a job", "Save a job for "],
  [
    ChartNoAxesColumn,
    "Check my response rate",
    "How many applications have I sent and what is my response rate?",
  ],
  [UserRoundPen, "Update my profile", "Update my profile with "],
] as const

function Proposal({
  turn,
  decide,
  busy,
  requestEdit,
}: {
  turn: Turn
  decide: (apply: boolean) => void
  busy: boolean
  requestEdit: () => void
}) {
  const proposal = turn.proposal
  if (!proposal) return null
  const label = actions[proposal.action]
  const href =
    proposal.action === "save_job" || proposal.action === "link_resume"
      ? "/applications"
      : proposal.action === "remember" || proposal.action === "revise"
        ? "/knowledge"
        : "/profile"
  return (
    <section className="chat-change">
      <h2 className="text-sm font-semibold">{label}</h2>
      {proposal.action === "draft_resume" ? (
        <>
          <p className="my-2 text-sm text-muted-foreground">
            {proposal.saved?.name ?? proposal.values.name}
          </p>
          <details className="mb-4 text-sm" open={turn.state === "pending"}>
            <summary className="cursor-pointer">Review resume</summary>
            <p className="my-3 max-h-80 overflow-y-auto rounded-lg border p-4 leading-relaxed">
              {proposal.values.cv}
            </p>
          </details>
          {proposal.saved && (
            <div className="mb-3 flex flex-wrap gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() =>
                  downloadResume(proposal.saved!.id, proposal.saved!.name)
                }
              >
                Download PDF
              </Button>
              <Button variant="outline" size="sm" asChild>
                <Link href={"/studio?resume=" + proposal.saved.id}>
                  Open in studio
                </Link>
              </Button>
            </div>
          )}
        </>
      ) : proposal.link ? (
        <dl>
          <dt>Job</dt>
          <dd>{proposal.link.job}</dd>
          {proposal.link.previous && (
            <>
              <dt>Previous</dt>
              <dd>{proposal.link.previous}</dd>
            </>
          )}
          <dt>
            {proposal.link.status === "saved" && !proposal.values.applied_on
              ? "Planned"
              : "Resume used"}
          </dt>
          <dd>{proposal.link.resume}</dd>
          {proposal.values.applied_on && (
            <>
              <dt>Mark applied</dt>
              <dd>{proposal.values.applied_on}</dd>
            </>
          )}
        </dl>
      ) : (
        <dl>
          {proposal.previous && (
            <>
              <dt>Previous</dt>
              <dd className="text-muted-foreground">{proposal.previous}</dd>
            </>
          )}
          {Object.entries(proposal.values)
            .filter(([key]) => key !== "id")
            .map(([key, value]) => (
              <div className="contents" key={key}>
                <dt>{key}</dt>
                <dd>
                  {key === "scope"
                    ? scopes[value as Note["scope"]]
                    : key === "kind"
                      ? kinds[value as Note["kind"]]
                      : value}
                </dd>
              </div>
            ))}
        </dl>
      )}
      {turn.state === "pending" ? (
        <div className="flex flex-wrap justify-end gap-2">
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            onClick={() => decide(false)}
          >
            Dismiss
          </Button>
          {proposal.action === "draft_resume" && (
            <Button
              variant="outline"
              size="sm"
              disabled={busy}
              onClick={requestEdit}
            >
              Request changes
            </Button>
          )}
          <Button size="sm" disabled={busy} onClick={() => decide(true)}>
            <Check />
            {proposal.action === "draft_resume" ? "Save to profile" : "Apply"}
          </Button>
        </div>
      ) : turn.state === "applied" ? (
        <Link
          className="flex items-center gap-1 text-xs font-medium text-primary"
          href={href}
        >
          <Check size={14} />
          Applied · View
          <ArrowUpRight size={14} />
        </Link>
      ) : (
        <span className="text-xs text-muted-foreground">Dismissed</span>
      )}
    </section>
  )
}

export default function Assistant() {
  const [workspace, setWorkspace] = useState<Threads>()
  const [turns, setTurns] = useState<Turn[]>([])
  const [resumeIds, setResumeIds] = useState<number[]>([])
  const [editDraft, setEditDraft] = useState<Turn>()
  const [text, setText] = useState("")
  const [pending, setPending] = useState("")
  const [busy, setBusy] = useState(false)
  const [modal, setModal] = useState<
    "history" | "model" | "delete" | "resume"
  >()
  const [error, setError] = useState("")
  const [choice, setChoice] = usePreference<ModelChoice | null>(
    "assistant.choice",
    null
  )
  const input = useRef<HTMLTextAreaElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const thread = turns[0]?.thread
  const selected =
    choice && workspace?.providers.some((p) => p.id === choice.provider)
      ? choice
      : null
  function load(signal?: AbortSignal) {
    return assistant<Threads>("threads", undefined, "GET", signal).then(
      (result) => {
        if (signal?.aborted) return
        if (result.data) setWorkspace(result.data)
        setError(result.error ?? "")
      }
    )
  }
  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal).then(() => {
      const id = Number(
        new URLSearchParams(window.location.search).get("resume")
      )
      if (id && !controller.signal.aborted) setResumeIds([id])
    })
    return () => controller.abort()
  }, [])
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [turns.length, pending, thread])
  async function open(id?: string) {
    setModal(undefined)
    setEditDraft(undefined)
    setError("")
    if (id) {
      setBusy(true)
      const r = await assistant<Turn[]>("threads/" + id)
      setBusy(false)
      if (!r.data) {
        toast.error(r.error)
        return
      }
      setTurns(r.data)
      setResumeIds(
        (r.data.at(-1)?.attachments ?? [])
          .filter((a) =>
            workspace?.resumes?.some((r) => r.id === a.id && r.name === a.name)
          )
          .map((a) => a.id)
      )
    } else {
      setTurns([])
      setResumeIds([])
    }
    setText("")
    input.current?.focus()
  }
  async function send() {
    const question = text.trim()
    if (!question || busy) return
    if (!selected) {
      setModal("model")
      return
    }
    setPending(question)
    setBusy(true)
    setText("")
    setError("")
    const result = await assistant<Turn>("ask", {
      ...selected,
      question,
      thread,
      resume_ids: resumeIds,
      draft_id: editDraft?.id,
    })
    setPending("")
    setBusy(false)
    if (!result.data) {
      setText(question)
      setError(result.error)
      return
    }
    const turn = result.data
    setEditDraft(undefined)
    setTurns((prev) => [...prev, turn])
    if (workspace)
      setWorkspace({
        ...workspace,
        threads: [
          {
            id: turn.thread,
            title: turns[0]?.question.slice(0, 90) ?? question.slice(0, 90),
          },
          ...workspace.threads.filter((t) => t.id !== turn.thread),
        ],
      })
    input.current?.focus()
  }
  async function decide(id: number, apply: boolean) {
    setBusy(true)
    const result = await assistant<Turn>(
      "turns/" + id + "/" + (apply ? "apply" : "dismiss"),
      {}
    )
    setBusy(false)
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setTurns((prev) => prev.map((t) => (t.id === id ? result.data : t)))
    if (result.data.proposal?.saved) void load()
  }
  async function forget() {
    setBusy(true)
    const result = await assistant("threads/" + thread, undefined, "DELETE")
    setBusy(false)
    if (result.error) {
      toast.error(result.error)
      return
    }
    void open()
    void load()
  }
  return (
    <div className="chat">
      <header>
        <h1 className="truncate">
          {turns[0]?.question ?? <span className="sr-only">New chat</span>}
        </h1>
        <Button variant="ghost" size="sm" asChild>
          <Link href="/knowledge" aria-label="Knowledge">
            <BookOpen />
            <span className="hidden sm:inline">Knowledge</span>
          </Link>
        </Button>
        <Button
          variant="ghost"
          size="icon"
          title="History"
          aria-label="History"
          disabled={busy}
          onClick={() => {
            void load()
            setModal("history")
          }}
        >
          <History />
        </Button>
        {thread && (
          <Button
            variant="ghost"
            size="icon"
            aria-label="Delete conversation"
            disabled={busy}
            onClick={() => setModal("delete")}
          >
            <Trash2 />
          </Button>
        )}
        {thread && (
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => open()}
            aria-label="New chat"
          >
            <SquarePen />
            <span className="hidden sm:inline">New chat</span>
          </Button>
        )}
      </header>
      <div ref={log} className="chat-log" role="log" aria-label="Conversation">
        {!turns.length && !pending ? (
          <div className="chat-start">
            <MessagesMark />
            <h2>What’s next in your search?</h2>
            <div className="chat-starters">
              {starters.map(([Icon, label, prompt]) => (
                <button
                  key={label}
                  onClick={() => {
                    setText(prompt)
                    input.current?.focus()
                  }}
                >
                  <Icon size={17} />
                  {label}
                  <ArrowUpRight size={15} />
                </button>
              ))}
            </div>
          </div>
        ) : null}
        {turns.map((t) => (
          <article key={t.id}>
            {!!t.attachments?.length && (
              <div className="mb-1 text-right text-xs text-muted-foreground">
                {t.attachments.map((a) => a.name).join(" · ")}
              </div>
            )}
            <p className="chat-question">{t.question}</p>
            <div className="chat-byline">
              <MessagesMark />
              {t.provider}
              <span>{t.model}</span>
            </div>
            <p>{t.answer}</p>
            <Proposal
              turn={t}
              busy={busy}
              decide={(apply) => decide(t.id, apply)}
              requestEdit={() => {
                setEditDraft(t)
                input.current?.focus()
              }}
            />
          </article>
        ))}
        {pending && (
          <article>
            <p className="chat-question">{pending}</p>
            <div className="chat-byline" role="status">
              <LoaderCircle size={16} className="motion-safe:animate-spin" />
              Thinking…
            </div>
          </article>
        )}
      </div>
      <div className="chat-footer">
        {error && (
          <div role="alert" className="mb-3 text-sm text-destructive">
            {error}{" "}
            {!workspace && (
              <Button variant="ghost" onClick={() => load()}>
                Retry
              </Button>
            )}
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void send()
          }}
        >
          {editDraft && (
            <button
              type="button"
              className="inline-flex max-w-full items-center gap-1 p-1 text-sm text-primary"
              onClick={() => setEditDraft(undefined)}
            >
              <span className="truncate">
                Editing {editDraft.proposal?.values.name}
              </span>
              <X size={14} />
            </button>
          )}
          {!!resumeIds.length && (
            <div className="mb-1 flex flex-wrap gap-2 px-1">
              {resumeIds.map((id) => (
                <button
                  key={id}
                  type="button"
                  disabled={busy}
                  className="inline-flex max-w-full items-center gap-1.5 rounded-md border px-2 py-1 text-xs hover:bg-muted"
                  title="Remove resume"
                  onClick={() =>
                    setResumeIds((ids) => ids.filter((i) => i !== id))
                  }
                >
                  <FileText size={13} />
                  <span className="truncate">
                    {workspace?.resumes?.find((r) => r.id === id)?.name ??
                      "Unavailable resume #" + id}
                  </span>
                  <X size={13} />
                </button>
              ))}
            </div>
          )}
          <textarea
            aria-label="Message"
            ref={input}
            value={text}
            readOnly={!!pending}
            rows={2}
            maxLength={12000}
            placeholder={
              editDraft
                ? "What should change?"
                : "Ask about a job or share a detail…"
            }
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault()
                void send()
              }
            }}
          />
          <div className="flex items-center justify-between gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-label="Attach resume"
              title="Attach resume"
              disabled={busy || !workspace}
              onClick={() => {
                void load()
                setModal("resume")
              }}
            >
              <FileText />
              <span className="hidden sm:inline">Resume</span>
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="mr-auto min-w-0 shrink text-muted-foreground"
              disabled={!workspace || busy}
              onClick={() => setModal("model")}
            >
              <span className="truncate">
                {selected
                  ? [
                      selected.provider === "codex"
                        ? "Codex"
                        : selected.provider,
                      selected.model,
                      selected.effort,
                    ]
                      .filter(Boolean)
                      .join(" · ")
                  : workspace?.providers.length === 0
                    ? "Connect provider"
                    : "Choose model"}
              </span>
              <ChevronDown />
            </Button>
            <Button
              type="submit"
              size="icon"
              disabled={busy || !text.trim() || !workspace}
              aria-label={
                selected ? "Send message" : "Choose model to continue"
              }
            >
              <ArrowUp />
            </Button>
          </div>
        </form>
      </div>
      {modal === "resume" && (
        <Dialog
          open
          onOpenChange={(v) => {
            if (!v) setModal(undefined)
          }}
        >
          <DialogContent className="overflow-y-auto">
            <DialogHeader>
              <DialogTitle>Choose resumes</DialogTitle>
            </DialogHeader>
            <p className="text-sm text-muted-foreground">
              Share up to two resumes with your model. Selected files stay
              attached until you remove them.
            </p>
            <div className="grid max-h-72 gap-1 overflow-auto">
              {workspace?.resumes?.length ? (
                workspace.resumes.map((r) => (
                  <label
                    key={r.id}
                    className="flex cursor-pointer items-center gap-3 rounded-lg p-3 text-sm wrap-anywhere hover:bg-muted"
                  >
                    <input
                      type="checkbox"
                      className="accent-primary"
                      checked={resumeIds.includes(r.id)}
                      disabled={
                        resumeIds.length >= 2 && !resumeIds.includes(r.id)
                      }
                      onChange={(e) =>
                        setResumeIds(
                          e.target.checked
                            ? [...resumeIds, r.id]
                            : resumeIds.filter((i) => i !== r.id)
                        )
                      }
                    />
                    {r.name}
                  </label>
                ))
              ) : (
                <Link
                  className="text-sm text-primary underline"
                  href="/profile"
                >
                  Upload a resume in Profile
                </Link>
              )}
            </div>
            <DialogFooter>
              <Button variant="ghost" onClick={() => setResumeIds([])}>
                Clear
              </Button>
              <Button onClick={() => setModal(undefined)}>Done</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
      {modal === "model" && workspace && (
        <ProviderDialog
          chat
          providers={workspace.providers}
          send={(choice) => {
            setChoice(choice)
            setModal(undefined)
          }}
          onClose={() => setModal(undefined)}
        />
      )}
      <Dialog
        open={modal === "history" || modal === "delete"}
        onOpenChange={(v) => {
          if (!v) setModal(undefined)
        }}
      >
        <DialogContent className="overflow-y-auto">
          <DialogHeader>
            <DialogTitle>
              {modal === "delete" ? "Delete conversation?" : "History"}
            </DialogTitle>
          </DialogHeader>
          {modal === "delete" ? (
            <>
              <p className="text-sm">
                Messages and pending suggestions will be removed. Applied
                changes stay in your workspace.
              </p>
              <DialogFooter>
                <Button variant="ghost" onClick={() => setModal(undefined)}>
                  Cancel
                </Button>
                <Button variant="destructive" disabled={busy} onClick={forget}>
                  Delete
                </Button>
              </DialogFooter>
            </>
          ) : (
            <div className="grid min-w-0 gap-1">
              {workspace?.threads.length ? (
                workspace.threads.map((t) => (
                  <button
                    key={t.id}
                    className="flex min-w-0 items-center gap-2 rounded-lg px-3 py-2 text-sm hover:bg-muted"
                    onClick={() => open(t.id)}
                  >
                    <MessageSquare size={15} />
                    <span className="truncate">{t.title}</span>
                  </button>
                ))
              ) : (
                <p className="text-sm text-muted-foreground">
                  No conversations yet.
                </p>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}

function MessagesMark() {
  return (
    <svg
      className="chat-mark"
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M5 19V10a5 5 0 0 1 5-5h12M11 26V16a5 5 0 0 1 5-5h11v9a5 5 0 0 1-5 5h-6l-5 3z"
        stroke="currentColor"
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
