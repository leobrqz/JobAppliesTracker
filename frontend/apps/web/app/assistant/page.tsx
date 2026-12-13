"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { DefaultChatTransport, type UIMessage } from "ai"
import { useChat } from "@ai-sdk/react"
import {
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  BriefcaseBusiness,
  Check,
  ChartNoAxesColumn,
  ChevronDown,
  FileText,
  GitBranch,
  History as HistoryIcon,
  LoaderCircle,
  Paperclip,
  Pencil,
  RotateCcw,
  Square,
  SquarePen,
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
import { toast } from "sonner"
import {
  assistant,
  actions,
  extractFile,
  kinds,
  scopes,
  streamUrl,
  type Branch,
  type ChatFile,
  type Mention,
  type Note,
  type Results,
  type Source,
  type Threads,
  type ToolStep,
  type Turn,
} from "@/services/assistant.service"
import type { ModelChoice } from "@/services/studio.service"
import { downloadResume } from "@/services/resumes.service"
import { usePreference } from "@/hooks/usePreference"
import { ProviderDialog } from "../studio/ProviderDialog"
import { History } from "./History"
import { Message, MessageAction, MessageActions, MessageResponse } from "./Message"
import { Prompt } from "./Prompt"
import { ToolResults } from "./Results"
import "../studio/studio.css"
import "./assistant.css"

type ChatMetadata = {
  thread?: string
  turnIds?: number[]
  provider?: string
  model?: string
  attachments?: string[]
}
type ChatData = {
  tool: ToolStep
  source: Source
  jobs: NonNullable<Results["jobs"]>
  metrics: NonNullable<Results["metrics"]>
  usage: NonNullable<Results["usage"]>
  turns: { thread: string; turns: Turn[] }
}
type AssistantMessage = UIMessage<ChatMetadata, ChatData>
type RequestContext = {
  provider?: string
  model?: string
  effort?: string
  thread?: string
  resume_ids: number[]
  draft_id?: number
  mentions: { kind: "job" | "experience" | "project"; id: number }[]
  files: ChatFile[]
}

const starters = [
  [BriefcaseBusiness, "Review saved jobs", "Which saved jobs fit my experience best?"],
  [ChartNoAxesColumn, "Check my response rate", "How many applications have I sent and what is my response rate?"],
] as const

function textOf(message: AssistantMessage) {
  return message.parts
    .filter((part) => part.type === "text")
    .map((part) => (part.type === "text" ? part.text : ""))
    .join("")
}

function dataOf<T>(message: AssistantMessage, name: string): T[] {
  return message.parts.flatMap((part) => {
    const value = part as { type: string; data?: T }
    return value.type === `data-${name}` && value.data !== undefined ? [value.data] : []
  })
}

function resultsOf(message: AssistantMessage): Results | undefined {
  const tools = dataOf<ToolStep>(message, "tool")
  const sources = dataOf<Source>(message, "source")
  const jobs = dataOf<NonNullable<Results["jobs"]>>(message, "jobs").at(-1)
  const metrics = dataOf<NonNullable<Results["metrics"]>>(message, "metrics").at(-1)
  const usage = dataOf<NonNullable<Results["usage"]>>(message, "usage").at(-1)
  if (!tools.length && !sources.length && !jobs && !metrics && !usage) return undefined
  const latestTools = new Map<string, ToolStep>()
  tools.forEach((tool) => latestTools.set(tool.id, tool))
  return {
    tools: [...latestTools.values()],
    sources,
    jobs,
    metrics,
    usage,
  }
}

function messagesFromTurns(rows: Turn[]): AssistantMessage[] {
  const messages: AssistantMessage[] = []
  for (let index = 0; index < rows.length; ) {
    const first = rows[index]
    if (!first) break
    const group = [first]
    index += 1
    while (index < rows.length) {
      const next = rows[index]
      if (!next || next.question || next.answer) break
      group.push(next)
      index += 1
    }
    const ids = group.map((turn) => turn.id)
    const names = (first.attachments ?? [])
      .map((attachment) => attachment.name ?? attachment.title)
      .filter((name): name is string => !!name)
    const metadata: ChatMetadata = {
      thread: first.thread,
      turnIds: ids,
      provider: first.provider,
      model: first.model ?? undefined,
      attachments: names,
    }
    if (first.question) {
      messages.push({
        id: `user-${first.id}`,
        role: "user",
        metadata,
        parts: [{ type: "text", text: first.question }],
      })
    }
    const parts: AssistantMessage["parts"] = []
    if (first.answer) parts.push({ type: "text", text: first.answer })
    const extra = first.extra
    for (const tool of extra?.tools ?? []) parts.push({ type: "data-tool", data: tool })
    for (const source of extra?.sources ?? []) parts.push({ type: "data-source", data: source })
    if (extra?.jobs) parts.push({ type: "data-jobs", data: extra.jobs })
    if (extra?.metrics) parts.push({ type: "data-metrics", data: extra.metrics })
    if (extra?.usage) parts.push({ type: "data-usage", data: extra.usage })
    if (group.some((turn) => turn.proposal)) {
      parts.push({ type: "data-turns", data: { thread: first.thread, turns: group } })
    }
    if (parts.length) {
      messages.push({
        id: `assistant-${first.id}`,
        role: "assistant",
        metadata,
        parts,
      })
    }
  }
  return messages
}

function Proposal({
  turn,
  busy,
  decide,
  requestEdit,
  editDraft,
  openStudio,
}: {
  turn: Turn
  busy: boolean
  decide: (apply: boolean) => void
  requestEdit: () => void
  editDraft: () => void
  openStudio: () => void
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
          <details className="mb-3 text-sm" open={turn.state === "pending"}>
            <summary className="cursor-pointer">Review resume</summary>
            <p className="my-3 max-h-64 overflow-y-auto rounded-lg border p-4 leading-relaxed">
              {String(proposal.values.cv ?? "")}
            </p>
          </details>
          <div className="mb-3 flex flex-wrap gap-2">
            {turn.state === "pending" && (
              <Button variant="outline" size="sm" disabled={busy} onClick={editDraft}>
                Edit draft
              </Button>
            )}
            {proposal.saved ? (
              <>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void downloadResume(proposal.saved!.id, proposal.saved!.name)}
                >
                  Download PDF
                </Button>
                <Button variant="outline" size="sm" asChild>
                  <Link href={`/studio?resume=${proposal.saved.id}`}>Open in Studio</Link>
                </Button>
              </>
            ) : (
              <Button variant="outline" size="sm" disabled={!proposal.values.cv} onClick={openStudio}>
                Open in Studio
                <ArrowUpRight />
              </Button>
            )}
          </div>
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
          <dt>{proposal.link.status === "saved" && !proposal.values.applied_on ? "Planned" : "Resume used"}</dt>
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
                      : String(value)}
                </dd>
              </div>
            ))}
        </dl>
      )}
      {turn.state === "pending" ? (
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" size="sm" disabled={busy} onClick={() => decide(false)}>
            Dismiss
          </Button>
          {proposal.action === "draft_resume" && (
            <Button variant="outline" size="sm" disabled={busy} onClick={requestEdit}>
              Request changes
            </Button>
          )}
          <Button size="sm" disabled={busy} onClick={() => decide(true)}>
            <Check />
            {proposal.action === "draft_resume" ? "Save to profile" : "Apply"}
          </Button>
        </div>
      ) : turn.state === "applied" ? (
        <Link className="flex items-center gap-1 text-xs font-medium text-primary" href={href}>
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
  const router = useRouter()
  const [workspace, setWorkspace] = useState<Threads>()
  const [turns, setTurns] = useState<Turn[]>([])
  const [threadId, setThreadId] = useState<string>()
  const [resumeIds, setResumeIds] = useState<number[]>([])
  const [mentions, setMentions] = useState<Mention[]>([])
  const [files, setFiles] = useState<ChatFile[]>([])
  const [text, setText] = useState("")
  const [requestDraftId, setRequestDraftId] = useState<number>()
  const [draftPanelId, setDraftPanelId] = useState<number>()
  const [draftEdits, setDraftEdits] = useState<Record<number, string>>({})
  const [pending, setPending] = useState("")
  const [fallbackBusy, setFallbackBusy] = useState(false)
  const [fileBusy, setFileBusy] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [modal, setModal] = useState<"model" | "resume">()
  const [historyOpen, setHistoryOpen] = useState(false)
  const [error, setError] = useState("")
  const [choice, setChoice] = usePreference<ModelChoice | null>("assistant.choice", null)
  const input = useRef<HTMLTextAreaElement>(null)
  const filePicker = useRef<HTMLInputElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const fallbackAbort = useRef<AbortController | undefined>(undefined)
  const requestContext = useRef<RequestContext | undefined>(undefined)
  const selected =
    choice && workspace?.providers.some((provider) => provider.id === choice.provider)
      ? choice
      : null

  const onData = useCallback((part: { type: string; data: unknown }) => {
    if (part.type !== "data-turns") return
    const result = part.data as { thread: string; turns: Turn[] }
    if (!result?.thread || !Array.isArray(result.turns)) return
    setThreadId(result.thread)
    if (requestContext.current) requestContext.current.thread = result.thread
    setTurns((previous) => {
      const byId = new Map(previous.map((turn) => [turn.id, turn]))
      result.turns.forEach((turn) => byId.set(turn.id, turn))
      return [...byId.values()].sort((a, b) => a.id - b.id)
    })
    const first = result.turns[0]
    setWorkspace((previous) => previous
      ? {
          ...previous,
          threads: [
            { id: result.thread, title: first?.question?.slice(0, 90) || "Career chat" },
            ...previous.threads.filter((item) => item.id !== result.thread),
          ],
        }
      : previous)
  }, [])

  const transport = useMemo(
    () => new DefaultChatTransport<AssistantMessage>({
      api: streamUrl,
      prepareSendMessagesRequest: ({ id, messages, trigger, messageId, body }) => {
        const latestUser = [...messages].reverse().find((message) => message.role === "user")
        return {
          body: {
            ...(body ?? {}),
            id,
            messageId,
            trigger,
            messages: latestUser
              ? [{ role: "user", parts: [{ type: "text", text: textOf(latestUser) }] }]
              : [],
          },
        }
      },
    }),
    []
  )
  const {
    messages,
    setMessages,
    sendMessage,
    regenerate,
    stop,
    status,
    error: sdkError,
    clearError,
  } = useChat<AssistantMessage>({
    id: "career-assistant",
    transport,
    onData,
  })

  const busy = fallbackBusy || status === "submitted" || status === "streaming"

  const load = useCallback(async (signal?: AbortSignal) => {
    const result = await assistant<Threads>("threads", undefined, "GET", signal)
    if (signal?.aborted) return
    if (result.data) setWorkspace(result.data)
    setError(result.error ?? "")
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(() => {
      void assistant<Threads>("threads", undefined, "GET", controller.signal).then((result) => {
        if (controller.signal.aborted) return
        if (result.data) setWorkspace(result.data)
        setError(result.error ?? "")
        const id = Number(new URLSearchParams(window.location.search).get("resume"))
        if (id) setResumeIds([id])
      })
    }, 0)
    return () => { clearTimeout(timer); controller.abort() }
  }, [])

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [messages.length, turns.length, pending, status, threadId])

  async function open(id?: string) {
    if (busy) return
    setModal(undefined)
    setHistoryOpen(false)
    setRequestDraftId(undefined)
    setDraftPanelId(undefined)
    setError("")
    clearError()
    if (id) {
      setFallbackBusy(true)
      const result = await assistant<Turn[]>(`threads/${id}`)
      setFallbackBusy(false)
      if (!result.data) {
        toast.error(result.error)
        return
      }
      setThreadId(id)
      setTurns(result.data)
      setMessages(messagesFromTurns(result.data))
      requestContext.current = {
        provider: selected?.provider,
        model: selected?.model,
        effort: selected?.effort,
        thread: id,
        resume_ids: [],
        mentions: [],
        files: [],
      }
      setResumeIds(
        result.data.at(-1)?.attachments
          ?.filter((item) => item.kind === "resume" && item.id)
          .map((item) => item.id) ?? []
      )
    } else {
      setThreadId(undefined)
      setTurns([])
      setMessages([])
      setResumeIds([])
      requestContext.current = undefined
    }
    setMentions([])
    setFiles([])
    setText("")
    input.current?.focus()
  }

  function makeRequestContext(question: string): RequestContext {
    const mentioned = mentions
      .filter((mention) => mention.kind !== "resume" && question.includes(`@${mention.title}`))
      .map((mention) => ({ kind: mention.kind as "job" | "experience" | "project", id: mention.id }))
    return {
      provider: selected?.provider,
      model: selected?.model,
      effort: selected?.effort,
      thread: threadId,
      resume_ids: resumeIds,
      draft_id: requestDraftId,
      mentions: mentioned,
      files,
    }
  }

  async function send() {
    const question = text.trim()
    if (!question || busy || fileBusy) return
    if (!selected) {
      setModal("model")
      return
    }
    const context = makeRequestContext(question)
    requestContext.current = context
    setPending(question)
    setText("")
    setError("")
    clearError()

    if (workspace?.streaming === true) {
      const attachments = files.map((file) => file.name)
      const request = sendMessage(
        { text: question, metadata: { attachments } },
        { body: context }
      )
      setMentions([])
      setFiles([])
      setRequestDraftId(undefined)
      setPending("")
      try {
        await request
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : "The assistant could not finish.")
        setText(question)
      }
      return
    }

    const controller = new AbortController()
    fallbackAbort.current = controller
    setFallbackBusy(true)
    const result = await assistant<Turn>(
      "ask",
      { ...context, question },
      "POST",
      controller.signal
    )
    fallbackAbort.current = undefined
    setFallbackBusy(false)
    setPending("")
    setMentions([])
    setFiles([])
    setRequestDraftId(undefined)
    if (controller.signal.aborted) return
    if (!result.data) {
      setText(question)
      setError(result.error)
      return
    }
    const nextTurns = [...turns, result.data]
    setThreadId(result.data.thread)
    setTurns(nextTurns)
    setMessages(messagesFromTurns(nextTurns))
    void load()
    input.current?.focus()
  }

  async function decide(turn: Turn, apply: boolean) {
    const result = await assistant<Turn>(
      `turns/${turn.id}/${apply ? "apply" : "dismiss"}?version=${turn.version ?? 1}`,
      {},
      "POST"
    )
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setTurns((previous) => previous.map((item) => item.id === turn.id ? result.data! : item))
    if (result.data.proposal?.saved) void load()
  }

  async function saveDraft() {
    const turn = turns.find((item) => item.id === draftPanelId)
    if (!turn || !draftText.trim()) return
    const result = await assistant<Turn>(`drafts/${turn.id}`, {
      cv: draftText,
      version: turn.version ?? 1,
    }, "PATCH")
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setTurns((previous) => previous.map((item) => item.id === turn.id ? result.data! : item))
    setDraftEdits((previous) => ({ ...previous, [turn.id]: String(result.data!.proposal?.values.cv ?? draftText) }))
    toast.success("Draft updated")
  }

  function openStudio(turn: Turn) {
    if (turn.proposal?.action !== "draft_resume") return
    sessionStorage.setItem("jat:studio-draft", JSON.stringify({
      name: String(turn.proposal.values.name ?? "Assistant draft"),
      cv: String(turn.proposal.values.cv ?? ""),
    }))
    router.push("/studio?from=assistant")
  }

  async function branch(thread: string | undefined, turnId: number, include: boolean) {
    if (!thread) return null
    const result = await assistant<Branch>(`threads/${thread}/fork`, { turn_id: turnId, include })
    if (!result.data) {
      toast.error(result.error)
      return null
    }
    setThreadId(result.data.thread ?? undefined)
    if (requestContext.current) requestContext.current.thread = result.data.thread ?? undefined
    setTurns(result.data.turns)
    setMessages(messagesFromTurns(result.data.turns))
    setDraftPanelId(undefined)
    setRequestDraftId(undefined)
    void load()
    return result.data
  }

  async function editMessage(message: AssistantMessage) {
    const question = textOf(message)
    const turnId = message.metadata?.turnIds?.[0] ?? turns
      .filter((turn) => turn.question === question && (!message.metadata?.thread || turn.thread === message.metadata.thread))
      .at(-1)?.id
    if (turnId) {
      const responseThread = dataOf<{ thread: string; turns: Turn[] }>(message, "turns").at(-1)?.thread
      const forked = await branch(message.metadata?.thread ?? responseThread ?? threadId, turnId, false)
      if (!forked) return
    } else {
      setMessages((previous) => previous.slice(0, Math.max(0, previous.indexOf(message))))
    }
    setText(question)
    input.current?.focus()
  }

  async function addFiles(fileList: FileList | File[]) {
    const incoming = Array.from(fileList).slice(0, Math.max(0, 4 - files.length))
    if (!incoming.length) return
    setFileBusy(true)
    for (const file of incoming) {
      const result = await extractFile(file, selected ?? undefined)
      if (result.data) setFiles((previous) => [...previous, result.data!])
      else toast.error(`${file.name}: ${result.error}`)
    }
    setFileBusy(false)
  }

  function handleMention(mention: Mention, value: string, caret: number) {
    setText(value)
    if (mention.kind === "resume") {
      setResumeIds((previous) => previous.includes(mention.id) || previous.length >= 2
        ? previous
        : [...previous, mention.id])
    } else {
      setMentions((previous) => previous.some((item) => item.kind === mention.kind && item.id === mention.id)
        ? previous
        : [...previous, mention])
    }
    requestAnimationFrame(() => {
      input.current?.focus()
      input.current?.setSelectionRange(caret, caret)
    })
  }

  function onMentionResult(mention: Mention) {
    const before = `${text.trimEnd()} @${mention.title} `
    handleMention(mention, before, before.length)
  }

  const panelTurn = turns.find((turn) => turn.id === draftPanelId)
  const draftText = draftPanelId === undefined
    ? ""
    : draftEdits[draftPanelId] ?? String(panelTurn?.proposal?.values.cv ?? "")
  const streaming = workspace?.streaming === true
  const selectedLabel = selected
    ? [selected.provider === "codex" ? "Codex" : selected.provider, selected.model, selected.effort]
        .filter(Boolean).join(" · ")
    : workspace?.providers.length === 0 ? "Connect provider" : "Choose model"
  const activeDraft = (turn: Turn) => turns.find((item) => item.id === turn.id) ?? turn

  return (
    <div className={`chat-layout${draftPanelId ? " chat-layout--draft" : ""}`}>
      <div className="chat">
        <header>
          <h1 className="truncate">
            {turns.find((turn) => turn.question)?.question ?? <span className="sr-only">New chat</span>}
          </h1>
          <Button variant="ghost" size="sm" asChild>
            <Link href="/knowledge" aria-label="Knowledge"><BookOpen /><span className="hidden sm:inline">Knowledge</span></Link>
          </Button>
          <Button variant="ghost" size="icon" title="History" aria-label="History" disabled={busy} onClick={() => setHistoryOpen(true)}>
            <HistoryIcon />
          </Button>
          <Button variant="outline" size="sm" disabled={busy} onClick={() => void open()} aria-label="New chat">
            <SquarePen /><span className="hidden sm:inline">New chat</span>
          </Button>
        </header>

        <div
          ref={log}
          className={`chat-log${dragging ? " chat-log--dragging" : ""}`}
          role="log"
          aria-label="Conversation"
          onDragEnter={(event) => { event.preventDefault(); setDragging(true) }}
          onDragOver={(event) => event.preventDefault()}
          onDragLeave={(event) => { if (event.currentTarget === event.target) setDragging(false) }}
          onDrop={(event) => {
            event.preventDefault()
            setDragging(false)
            void addFiles(event.dataTransfer.files)
          }}
        >
          {!messages.length && !pending && (
            <div className="chat-start">
              <MessagesMark />
              <h2>What’s next in your search?</h2>
              <div className="chat-starters">
                {starters.map(([Icon, label, prompt]) => (
                  <button key={label} onClick={() => { setText(prompt); input.current?.focus() }}>
                    <Icon size={17} />{label}<ArrowUpRight size={15} />
                  </button>
                ))}
                <button onClick={() => setModal("resume")}>
                  <FileText size={17} />Compare resumes<ArrowUpRight size={15} />
                </button>
              </div>
            </div>
          )}
          {messages.map((message, index) => {
            const content = textOf(message)
            const isLatestAssistant = message.role === "assistant" && index === messages.length - 1
            const turnResult = dataOf<{ thread: string; turns: Turn[] }>(message, "turns").at(-1)
            const cards = turnResult?.turns ?? []
            const messageThread = message.metadata?.thread ?? threadId
            return (
              <article key={message.id}>
                {!!message.metadata?.attachments?.length && message.role === "user" && (
                  <div className="mb-1 text-right text-xs text-muted-foreground">
                    {message.metadata.attachments.join(" · ")}
                  </div>
                )}
                <Message from={message.role}>
                  {message.role === "user" ? (
                    <p className="chat-question">{content}</p>
                  ) : (
                    <>
                      <div className="chat-byline">
                        <MessagesMark />
                        {message.metadata?.provider ?? selected?.provider ?? "Assistant"}
                        {message.metadata?.model && <span>{message.metadata.model}</span>}
                      </div>
                      <MessageResponse streaming={busy && isLatestAssistant}>{content}</MessageResponse>
                      <ToolResults
                        results={resultsOf(message)}
                        busy={busy}
                        mention={onMentionResult}
                      />
                      {cards.map((card) => {
                        const current = activeDraft(card)
                        return (
                          <Proposal
                            key={card.id}
                            turn={current}
                            busy={busy}
                            decide={(apply) => void decide(current, apply)}
                            requestEdit={() => { setRequestDraftId(current.id); input.current?.focus() }}
                            editDraft={() => setDraftPanelId(current.id)}
                            openStudio={() => openStudio(current)}
                          />
                        )
                      })}
                      <MessageActions>
                        {streaming && isLatestAssistant && !busy && (
                          <MessageAction label="Regenerate response" onClick={() => {
                            clearError()
                            void regenerate({ body: requestContext.current ?? makeRequestContext("") })
                          }}><RotateCcw /></MessageAction>
                        )}
                        {(message.metadata?.turnIds?.length || cards.length) && (
                          <MessageAction
                            label="Branch from this reply"
                            onClick={() => void branch(messageThread ?? turnResult?.thread, message.metadata?.turnIds?.at(-1) ?? cards.at(-1)!.id, true)}
                          ><GitBranchIcon /></MessageAction>
                        )}
                      </MessageActions>
                    </>
                  )}
                </Message>
                {message.role === "user" && !busy && (
                  <MessageActions className="justify-end">
                    <MessageAction label="Edit message" onClick={() => void editMessage(message)}><Pencil /></MessageAction>
                  </MessageActions>
                )}
              </article>
            )
          })}
          {pending && (
            <article>
              <p className="chat-question">{pending}</p>
              <div className="chat-byline" role="status"><LoaderCircle size={16} className="motion-safe:animate-spin" />Thinking…</div>
            </article>
          )}
          {dragging && <div className="chat-dropzone" role="status">Drop files to add them to this chat</div>}
        </div>

        <div className="chat-footer">
          {(error || sdkError) && (
            <div role="alert" className="mb-3 flex items-center gap-2 text-sm text-destructive">
              <span>{error || sdkError?.message || "The assistant could not finish."}</span>
              {streaming && status === "error" && (
                <Button variant="ghost" size="sm" onClick={() => {
                  clearError()
                  void regenerate({ body: requestContext.current ?? makeRequestContext("") })
                }}>Retry</Button>
              )}
              {!workspace && <Button variant="ghost" onClick={() => void load()}>Retry</Button>}
            </div>
          )}
          <form onSubmit={(event) => { event.preventDefault(); void send() }}>
            {requestDraftId && (
              <button type="button" className="mb-2 inline-flex max-w-full items-center gap-1 p-1 text-sm text-primary" onClick={() => setRequestDraftId(undefined)}>
                <span className="truncate">Revising {turns.find((turn) => turn.id === requestDraftId)?.proposal?.values.name ?? "resume draft"}</span><X size={14} />
              </button>
            )}
            {!!resumeIds.length && (
              <div className="mb-1 flex flex-wrap gap-2 px-1">
                {resumeIds.map((id) => (
                  <button key={id} type="button" disabled={busy} className="inline-flex max-w-full items-center gap-1.5 rounded-md border px-2 py-1 text-xs hover:bg-muted" title="Remove resume" onClick={() => setResumeIds((ids) => ids.filter((value) => value !== id))}>
                    <FileText size={13} /><span className="truncate">{workspace?.resumes?.find((resume) => resume.id === id)?.name ?? `Resume #${id}`}</span><X size={13} />
                  </button>
                ))}
              </div>
            )}
            {!!files.length && (
              <div className="mb-1 flex flex-wrap gap-2 px-1">
                {files.map((file, index) => (
                  <button key={`${file.name}-${index}`} type="button" disabled={busy} className="inline-flex max-w-full items-center gap-1.5 rounded-md border px-2 py-1 text-xs hover:bg-muted" title="Remove file" onClick={() => setFiles((previous) => previous.filter((_, i) => i !== index))}>
                    <Paperclip size={13} /><span className="truncate">{file.name}</span><X size={13} />
                  </button>
                ))}
              </div>
            )}
            <div className="relative">
              <Prompt
                input={input}
                text={text}
                update={setText}
                choose={handleMention}
                send={() => void send()}
                busy={busy || fileBusy}
                editing={!!requestDraftId}
              />
            </div>
            <input
              ref={filePicker}
              className="sr-only"
              type="file"
              multiple
              accept=".txt,.md,.csv,.pdf,.doc,.docx"
              aria-label="Choose files"
              onChange={(event) => {
                if (event.currentTarget.files) void addFiles(event.currentTarget.files)
                event.currentTarget.value = ""
              }}
            />
            <div className="flex items-center justify-between gap-2">
              <Button type="button" variant="outline" size="sm" aria-label="Attach files" title="Attach files" disabled={busy || fileBusy || files.length >= 4} onClick={() => filePicker.current?.click()}>
                {fileBusy ? <LoaderCircle className="motion-safe:animate-spin" /> : <Paperclip />}
                <span className="hidden sm:inline">Attach</span>
              </Button>
              <Button type="button" variant="outline" size="sm" aria-label="Attach resume" title="Attach resume" disabled={busy || !workspace} onClick={() => { void load(); setModal("resume") }}>
                <FileText /><span className="hidden sm:inline">Resumes</span>
              </Button>
              <Button type="button" variant="ghost" size="sm" className="mr-auto min-w-0 shrink text-muted-foreground" disabled={!workspace || busy} onClick={() => setModal("model")}>
                <span className="truncate">{selectedLabel}</span><ChevronDown />
              </Button>
              {busy ? (
                <Button type="button" variant="outline" size="icon" aria-label="Stop generating" title="Stop" onClick={() => {
                  if (streaming) void stop()
                  fallbackAbort.current?.abort()
                }}><Square /></Button>
              ) : (
                <Button type="submit" size="icon" disabled={!text.trim() || !workspace || fileBusy} aria-label={selected ? "Send message" : "Choose model to continue"}><ArrowUp /></Button>
              )}
            </div>
          </form>
        </div>
      </div>

      {draftPanelId && (
        <aside className="chat-draft" aria-label="Resume draft editor">
          <header>
            <div className="min-w-0">
              <p className="text-xs uppercase tracking-wide text-muted-foreground">Draft editor</p>
              <h2 className="truncate text-base font-semibold">{panelTurn?.proposal?.values.name ?? "Resume draft"}</h2>
            </div>
            <Button variant="ghost" size="icon" aria-label="Close draft editor" onClick={() => setDraftPanelId(undefined)}><X /></Button>
          </header>
          <textarea aria-label="Resume draft" value={draftText} maxLength={40000} onChange={(event) => {
            if (draftPanelId !== undefined) setDraftEdits((previous) => ({ ...previous, [draftPanelId]: event.target.value }))
          }} />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setDraftPanelId(undefined)}>Close</Button>
            <Button disabled={busy || draftText.trim().length < 15} onClick={() => void saveDraft()}>Save draft</Button>
          </div>
        </aside>
      )}

      {modal === "resume" && (
        <Dialog open onOpenChange={(value) => { if (!value) setModal(undefined) }}>
          <DialogContent className="overflow-y-auto">
            <DialogHeader><DialogTitle>Choose resumes</DialogTitle></DialogHeader>
            <p className="text-sm text-muted-foreground">Share up to two resumes with your model. They stay attached until removed.</p>
            <div className="grid max-h-72 gap-1 overflow-auto">
              {workspace?.resumes?.length ? workspace.resumes.map((resume) => (
                <label key={resume.id} className="flex cursor-pointer items-center gap-3 rounded-lg p-3 text-sm wrap-anywhere hover:bg-muted">
                  <input type="checkbox" className="accent-primary" checked={resumeIds.includes(resume.id)} disabled={resumeIds.length >= 2 && !resumeIds.includes(resume.id)} onChange={(event) => setResumeIds((previous) => event.target.checked ? [...previous, resume.id] : previous.filter((id) => id !== resume.id))} />
                  {resume.name}
                </label>
              )) : <Link className="text-sm text-primary underline" href="/profile">Upload a resume in Profile</Link>}
            </div>
            <DialogFooter>
              <Button variant="ghost" onClick={() => setResumeIds([])}>Clear</Button>
              <Button onClick={() => setModal(undefined)}>Done</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
      {modal === "model" && workspace && (
        <ProviderDialog
          chat
          providers={workspace.providers}
          send={(model) => { setChoice(model); setModal(undefined) }}
          onClose={() => setModal(undefined)}
        />
      )}
      <History
        show={historyOpen}
        current={threadId}
        open={(id) => void open(id)}
        close={() => setHistoryOpen(false)}
        refresh={() => void load()}
      />
    </div>
  )
}

function MessagesMark() {
  return (
    <svg className="chat-mark" viewBox="0 0 32 32" fill="none" aria-hidden="true">
      <path d="M5 19V10a5 5 0 0 1 5-5h12M11 26V16a5 5 0 0 1 5-5h11v9a5 5 0 0 1-5 5h-6l-5 3z" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function GitBranchIcon() {
  return <GitBranch />
}
