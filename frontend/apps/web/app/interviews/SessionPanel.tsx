"use client"

import { useState, type FormEvent } from "react"
import { Plus, Sparkles, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@workspace/ui/components/button"
import { interviews, type Answer, type LogQuestion, type Question, type SessionDetail } from "./service"
import { fieldClass, formatDay, modelPayload, providerLabel } from "./utils"
import type { Choice } from "./service"

type Props = {
  session: SessionDetail
  choice: Choice
  busy: string
  setBusy: (value: string) => void
  refresh: () => Promise<void>
  generate: (count: number) => Promise<void>
  deleteSession: () => Promise<void>
  chooseModel: () => void
}

function scoreTone(score: number | null) {
  if (!score) return ""
  return score >= 4 ? "high" : score <= 2 ? "low" : ""
}

function QuestionCard({
  item,
  index,
  sessionId,
  choice,
  onSaved,
  setBusy,
}: {
  item: Question
  index: number
  sessionId: number
  choice: Choice
  onSaved: () => Promise<void>
  setBusy: (value: string) => void
}) {
  const [answer, setAnswer] = useState(item.answer?.answer ?? "")
  const [busy, setQuestionBusy] = useState(false)

  async function submit() {
    if (!answer.trim()) return
    setQuestionBusy(true)
    setBusy(`Reviewing answer ${index + 1}`)
    const result = await interviews<{ question_id: number; answer: Answer }>(
      `/${sessionId}/answer`,
      { question_id: item.id, answer: answer.trim(), ...modelPayload(choice) }
    )
    setQuestionBusy(false)
    setBusy("")
    if (!result.data) return toast.error(result.error)
    toast.success("Feedback saved")
    await onSaved()
  }

  return (
    <article className="question-card" aria-labelledby={`question-${item.id}`}>
      <div className="q-head">
        <span className="q-num">{String(index + 1).padStart(2, "0")}</span>
        <span className="badge" data-tone={item.kind === "behavioral" ? "violet" : ""}>
          {item.kind === "behavioral" ? "Behavioral" : "Technical"}
        </span>
        {item.topic && <span className="badge" data-tone="amber">{item.topic}</span>}
        <span className="interview-source">{item.source === "offline" ? "Offline bank" : `${providerLabel(item.source)} question`}</span>
      </div>
      <h3 className="q-text" id={`question-${item.id}`}>{item.question}</h3>
      {item.guidance && (
        <details>
          <summary>What a strong answer should cover</summary>
          <p>{item.guidance}</p>
        </details>
      )}
      <label className="grid gap-1.5 text-sm font-medium">
        Your answer
        <textarea
          className={fieldClass}
          rows={5}
          maxLength={12_000}
          value={answer}
          onChange={(event) => setAnswer(event.target.value)}
          placeholder="Describe the context, what you did and what changed. Use a real example."
          aria-label={`Your answer to question ${index + 1}`}
        />
      </label>
      <div className="answer-row">
        <span className="mr-auto text-xs text-muted-foreground" aria-live="polite">
          {answer.trim().split(/\s+/).filter(Boolean).length} words
        </span>
        <Button size="sm" disabled={busy || !answer.trim()} onClick={() => void submit()}>
          <Sparkles />
          {item.answer ? "Review again" : "Get feedback"}
        </Button>
      </div>
      {item.answer?.feedback && (
        <div className="feedback" aria-label="Answer feedback">
          {item.answer.score !== null && (
            <strong className="score" data-tone={scoreTone(item.answer.score)} aria-label={`Score ${item.answer.score} out of 5`}>
              {item.answer.score}<span aria-hidden="true">/5</span>
            </strong>
          )}
          <div className="min-w-0">
            <strong className="block text-sm">Coach feedback</strong>
            <p className="mt-1 text-sm">{item.answer.feedback}</p>
            {item.answer.updated_at && <small className="mt-2 block text-xs text-muted-foreground">Reviewed {formatDay(item.answer.updated_at)}</small>}
          </div>
        </div>
      )}
    </article>
  )
}

function ActualQuestionForm({ session, refresh, setBusy }: {
  session: SessionDetail
  refresh: () => Promise<void>
  setBusy: (value: string) => void
}) {
  const [kind, setKind] = useState<"technical" | "behavioral">("technical")
  const [topic, setTopic] = useState("")
  const [question, setQuestion] = useState("")
  const [answer, setAnswer] = useState("")
  const [feedback, setFeedback] = useState("")
  const [score, setScore] = useState("")
  const [saving, setSaving] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!question.trim()) return
    setSaving(true)
    setBusy("Saving real interview question")
    const body: LogQuestion = {
      kind,
      topic: topic.trim(),
      question: question.trim(),
      ...(answer.trim() ? { answer: answer.trim() } : {}),
      ...(feedback.trim() ? { feedback: feedback.trim() } : {}),
      ...(score ? { score: Number(score) } : {}),
    }
    const result = await interviews<Question>(`/${session.id}/log`, body)
    setSaving(false)
    setBusy("")
    if (!result.data) return toast.error(result.error)
    setTopic("")
    setQuestion("")
    setAnswer("")
    setFeedback("")
    setScore("")
    toast.success("Question added to interview history")
    await refresh()
  }

  return (
    <form className="actual-question-form" onSubmit={submit}>
      <div>
        <p className="interview-eyebrow">Real interview log</p>
        <h3>Capture a question you were asked</h3>
        <p className="text-sm text-muted-foreground">Keep the question and your own notes for your next interview.</p>
      </div>
      <div className="form-grid">
        <label className="grid gap-1.5 text-sm font-medium">
          Type
          <select className={fieldClass} value={kind} onChange={(event) => setKind(event.target.value as "technical" | "behavioral")}>
            <option value="technical">Technical</option>
            <option value="behavioral">Behavioral</option>
          </select>
        </label>
        <label className="grid gap-1.5 text-sm font-medium">
          Topic
          <input className={fieldClass} maxLength={120} value={topic} onChange={(event) => setTopic(event.target.value)} placeholder="System design, conflict, SQL…" />
        </label>
      </div>
      <label className="grid gap-1.5 text-sm font-medium">
        Interview question
        <textarea className={fieldClass} rows={3} maxLength={2000} required value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="What did the interviewer ask?" />
      </label>
      <details className="actual-notes">
        <summary>Add answer notes and feedback</summary>
        <div className="grid gap-3 pt-3">
          <label className="grid gap-1.5 text-sm font-medium">
            Your answer notes
            <textarea className={fieldClass} rows={3} maxLength={12_000} value={answer} onChange={(event) => setAnswer(event.target.value)} placeholder="Capture what you remember saying." />
          </label>
          <label className="grid gap-1.5 text-sm font-medium">
            Self-review
            <textarea className={fieldClass} rows={2} maxLength={8_000} value={feedback} onChange={(event) => setFeedback(event.target.value)} placeholder="What went well? What would you add next time?" />
          </label>
          <label className="grid max-w-44 gap-1.5 text-sm font-medium">
            Self-score
            <select className={fieldClass} value={score} onChange={(event) => setScore(event.target.value)}>
              <option value="">No score</option>
              {[1, 2, 3, 4, 5].map((value) => <option key={value} value={value}>{value} / 5</option>)}
            </select>
          </label>
        </div>
      </details>
      <div className="answer-row">
        <Button disabled={saving || !question.trim()}><Plus /> Save question</Button>
      </div>
    </form>
  )
}

export function SessionPanel({ session, choice, busy, setBusy, refresh, generate, deleteSession, chooseModel }: Props) {
  const [count, setCount] = useState(3)
  const done = session.questions.filter((question) => question.answer?.feedback).length

  return (
    <section className="session-detail" aria-label="Interview session">
      <header>
        <div>
          <h2>{session.role || (session.kind === "behavioral" ? "Behavioral practice" : "Interview practice")}</h2>
          <p className="sub">{[session.company, formatDay(session.created_at)].filter(Boolean).join(" · ")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <span className="badge" data-tone={session.mode === "actual" ? "amber" : ""}>{session.mode === "actual" ? "Real interview" : "Practice"}</span>
          <span className="badge" data-tone={session.kind === "behavioral" ? "violet" : ""}>{session.kind}</span>
        </div>
        <Button size="icon" variant="ghost" aria-label="Delete interview session" title="Delete session" disabled={!!busy} onClick={() => void deleteSession()}>
          <Trash2 />
        </Button>
      </header>

      {session.mode === "practice" ? (
        <>
          <div className="practice-toolbar">
            <div>
              <strong>{session.questions.length} questions</strong>
              <span className="text-muted-foreground"> · {done} with feedback</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <label className="interview-count">
                More
                <select className={fieldClass} value={count} onChange={(event) => setCount(Number(event.target.value))} aria-label="Number of new questions">
                  {[1, 3, 5, 8].map((value) => <option key={value} value={value}>{value}</option>)}
                </select>
                questions
              </label>
              <Button size="sm" variant="outline" disabled={!!busy} onClick={() => void generate(count)}>
                <Sparkles /> Generate questions
              </Button>
              <Button size="sm" variant="ghost" disabled={!!busy} onClick={chooseModel}>
                {choice.provider === "offline" ? "Offline model" : `${providerLabel(choice.provider)} model`}
              </Button>
            </div>
          </div>
          {session.questions.length ? (
            <div className="question-list">
              {session.questions.map((question, index) => (
                <QuestionCard
                  key={`${question.id}:${question.answer?.answer ?? ""}`}
                  item={question}
                  index={index}
                  sessionId={session.id}
                  choice={choice}
                  onSaved={refresh}
                  setBusy={setBusy}
                />
              ))}
            </div>
          ) : (
            <div className="empty-interviews compact-empty">
              <h3>Start with a few focused questions</h3>
              <p>Questions use the saved job description and your profile experience when available.</p>
              <Button disabled={!!busy} onClick={() => void generate(count)}><Sparkles /> Generate questions</Button>
            </div>
          )}
        </>
      ) : (
        <>
          {session.questions.length > 0 && (
            <div className="actual-question-list">
              <h3>Questions logged · {session.questions.length}</h3>
              {session.questions.map((question, index) => (
                <article className="logged-question" key={question.id}>
                  <div className="q-head">
                    <span className="q-num">{String(index + 1).padStart(2, "0")}</span>
                    <span className="badge" data-tone={question.kind === "behavioral" ? "violet" : ""}>{question.kind}</span>
                    {question.topic && <span className="badge" data-tone="amber">{question.topic}</span>}
                  </div>
                  <p>{question.question}</p>
                  {question.answer && <details><summary>My answer notes</summary><p>{question.answer.answer}</p></details>}
                  {question.answer?.feedback && <details><summary>Self-review{question.answer.score ? ` · ${question.answer.score}/5` : ""}</summary><p>{question.answer.feedback}</p></details>}
                </article>
              ))}
            </div>
          )}
          <ActualQuestionForm session={session} refresh={refresh} setBusy={setBusy} />
        </>
      )}
      {busy && <p className="text-sm text-muted-foreground" role="status">{busy}…</p>}
    </section>
  )
}
