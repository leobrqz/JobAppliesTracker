"use client"

import { useCallback, useEffect, useState, type FormEvent } from "react"
import { CalendarDays, History as HistoryIcon, Plus, Sparkles, UserRound } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@workspace/ui/components/button"
import { PageHeader } from "../PageHeader"
import { interviews, type Choice, type Kind, type Mode, type SessionDetail, type SessionSummary, type Workspace } from "./service"
import { fieldClass, formatDay, modelPayload } from "./utils"
import { ModelButton } from "./ModelButton"
import { ModelDialog } from "./ModelDialog"
import { SessionPanel } from "./SessionPanel"
import { CoachTools } from "./CoachTools"
import { HistoryView } from "./HistoryView"
import "./interviews.css"

type Tab = "practice" | "coach" | "history"

function sessionTitle(session: SessionSummary) {
  return [session.role, session.company].filter(Boolean).join(" · ") ||
    (session.mode === "actual" ? "Real interview" : `${session.kind} practice`)
}

export default function InterviewsPage() {
  const [workspace, setWorkspace] = useState<Workspace>()
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [active, setActive] = useState<SessionDetail>()
  const [activeId, setActiveId] = useState<number>()
  const [tab, setTab] = useState<Tab>("practice")
  const [kind, setKind] = useState<Kind>("technical")
  const [mode, setMode] = useState<Mode>("practice")
  const [jobId, setJobId] = useState("")
  const [count, setCount] = useState(5)
  const [choice, setChoice] = useState<Choice>({ provider: "offline", model: "" })
  const [modelOpen, setModelOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [sessionLoading, setSessionLoading] = useState(false)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")
  const [attempt, retry] = useState(0)

  const loadSession = useCallback(async (id: number, quiet = false) => {
    if (!quiet) setSessionLoading(true)
    const result = await interviews<SessionDetail>(`/${id}`)
    if (result.data) {
      setActive(result.data)
      setActiveId(id)
      setSessions((current) => current.map((session) => session.id === id ? { ...session, ...result.data } : session))
    } else {
      toast.error(result.error)
    }
    if (!quiet) setSessionLoading(false)
  }, [])

  useEffect(() => {
    let current = true
    void interviews<Workspace>("/?compact=true").then(async (result) => {
      if (!current) return
      if (!result.data) {
        setError(result.error)
        setLoading(false)
        return
      }
      setWorkspace(result.data)
      setSessions(result.data.sessions)
      setLoading(false)
      const first = result.data.sessions[0]
      if (first) await loadSession(first.id)
    })
    return () => { current = false }
  }, [loadSession, attempt])

  async function generateFor(id: number, amount: number): Promise<void> {
    setBusy("Preparing questions")
    const result = await interviews<SessionDetail>(`/${id}/questions`, {
      count: amount,
      ...modelPayload(choice),
    })
    setBusy("")
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setActive(result.data)
    setActiveId(id)
    setSessions((current) => current.map((session) => session.id === id ? { ...session, ...result.data } : session))
    toast.success(`${result.data.questions.length} questions ready`)
  }

  async function createSession(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    setBusy(mode === "practice" ? "Starting practice" : "Starting interview log")
    const result = await interviews<SessionSummary>("/", {
      kind,
      mode,
      ...(jobId ? { application_id: Number(jobId) } : {}),
    })
    setBusy("")
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setSessions((current) => [result.data!, ...current])
    await loadSession(result.data.id)
    if (mode === "practice") await generateFor(result.data.id, count)
    else toast.success("Real interview log created")
  }

  async function deleteSession(): Promise<void> {
    const selected = active
    if (!selected || !window.confirm(`Delete this ${selected.mode === "actual" ? "real interview log" : "practice session"} and its answers?`)) return
    setBusy("Deleting session")
    const result = await interviews<{ deleted: number }>(`/${selected.id}`, undefined, "DELETE")
    setBusy("")
    if (!result.data) {
      toast.error(result.error)
      return
    }
    setSessions((current) => current.filter((session) => session.id !== selected.id))
    setActive(undefined)
    setActiveId(undefined)
    toast.success("Interview session deleted")
  }

  const refreshActive = active ? () => loadSession(active.id, true) : async () => {}
  const jobs = workspace?.jobs ?? []
  const providers = workspace?.providers ?? [{ id: "offline", model: "Offline question bank" }]
  const selectedSession = active

  return (
    <div className="interviews">
      <PageHeader title="Interview practice" subtitle="Prepare with your real experience, keep your answers, and learn from every conversation.">
        <ModelButton choice={choice} onClick={() => setModelOpen(true)} disabled={loading || !!busy} />
      </PageHeader>

      {modelOpen && workspace && <ModelDialog providers={providers} value={choice} onSelect={(value) => { setChoice(value); setModelOpen(false) }} onClose={() => setModelOpen(false)} />}

      <nav className="interview-tabs" role="group" aria-label="Interview workspace">
        <button type="button" aria-pressed={tab === "practice"} onClick={() => setTab("practice")}><Sparkles /> Practice</button>
        <button type="button" aria-pressed={tab === "coach"} onClick={() => setTab("coach")}><UserRound /> Coach tools</button>
        <button type="button" aria-pressed={tab === "history"} onClick={() => setTab("history")}><HistoryIcon /> History</button>
      </nav>

      {loading ? (
        <div className="interview-loading" role="status" aria-busy="true" aria-label="Loading interview workspace"><span /><span /><span /></div>
      ) : error ? (
        <div className="empty-interviews" role="alert"><h2>Interview workspace unavailable</h2><p>{error}</p><Button variant="outline" onClick={() => { setLoading(true); retry((value) => value + 1) }}>Try again</Button></div>
      ) : tab === "coach" ? (
        <CoachTools jobs={jobs} providers={providers} choice={choice} onChoice={setChoice} />
      ) : tab === "history" ? (
        <HistoryView jobs={jobs} />
      ) : (
        <div className="interview-layout">
          <aside className="interview-rail">
            <section className="interview-setup">
              <div className="setup-heading"><span><Plus size={17} /></span><div><h2>New session</h2><p>Choose a focus and get started.</p></div></div>
              <form className="grid gap-3" onSubmit={createSession}>
                <label className="grid gap-1.5 text-sm font-medium">
                  Session type
                  <select className={fieldClass} value={mode} onChange={(event) => setMode(event.target.value as Mode)}>
                    <option value="practice">Practice with coaching</option>
                    <option value="actual">Log a real interview</option>
                  </select>
                </label>
                <label className="grid gap-1.5 text-sm font-medium">
                  Target job
                  <select className={fieldClass} value={jobId} onChange={(event) => setJobId(event.target.value)}>
                    <option value="">No linked job</option>
                    {jobs.map((job) => <option key={job.id} value={job.id}>{[job.role, job.company].filter(Boolean).join(" · ")}</option>)}
                  </select>
                </label>
                <label className="grid gap-1.5 text-sm font-medium">
                  Focus
                  <select className={fieldClass} value={kind} onChange={(event) => setKind(event.target.value as Kind)}>
                    <option value="technical">Technical</option>
                    <option value="behavioral">Behavioral</option>
                    <option value="mixed">A mix of both</option>
                  </select>
                </label>
                {mode === "practice" && (
                  <label className="grid gap-1.5 text-sm font-medium">
                    Questions
                    <select className={fieldClass} value={count} onChange={(event) => setCount(Number(event.target.value))}>
                      {[3, 5, 8].map((value) => <option key={value} value={value}>{value} questions</option>)}
                    </select>
                  </label>
                )}
                <Button disabled={!!busy || (mode === "practice" && !providers.length)}>
                  {mode === "practice" ? <><Sparkles /> Start practice</> : <><CalendarDays /> Start interview log</>}
                </Button>
                <p className="setup-note">{mode === "practice" ? "Questions use the job description and profile experience when available." : "Record questions and notes after a real interview. Nothing is sent to an employer."}</p>
              </form>
            </section>

            <section className="session-history-rail" aria-label="Saved interview sessions">
              <div className="session-rail-heading"><h2>Past sessions</h2><span>{sessions.length}</span></div>
              {!sessions.length ? (
                <p className="session-rail-empty">Your sessions will stay here so you can review them later.</p>
              ) : (
                <div className="session-list">
                  {sessions.map((session) => (
                    <button key={session.id} className="session-item" aria-current={activeId === session.id ? "true" : undefined} disabled={sessionLoading || !!busy} onClick={() => void loadSession(session.id)}>
                      <strong>{sessionTitle(session)}</strong>
                      <span className="meta"><span className="badge" data-tone={session.mode === "actual" ? "amber" : ""}>{session.mode === "actual" ? "Real" : "Practice"}</span><span>{session.kind}</span><span>{session.question_count} Q</span><time>{formatDay(session.updated_at || session.created_at)}</time></span>
                    </button>
                  ))}
                </div>
              )}
            </section>
          </aside>

          <div className="interview-main">
            {sessionLoading ? (
              <div className="interview-loading panel-loading" role="status" aria-label="Opening interview session"><span /><span /></div>
            ) : selectedSession ? (
              <SessionPanel
                session={selectedSession}
                choice={choice}
                busy={busy}
                setBusy={setBusy}
                refresh={refreshActive}
                generate={(amount) => generateFor(selectedSession.id, amount)}
                deleteSession={deleteSession}
                chooseModel={() => setModelOpen(true)}
              />
            ) : (
              <div className="empty-interviews">
                <div className="empty-icon"><Sparkles /></div>
                <h2>Make the next conversation count</h2>
                <p>Start a focused practice session, or log questions from an interview you have already had.</p>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
