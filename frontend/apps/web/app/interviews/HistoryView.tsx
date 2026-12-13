"use client"

import { useEffect, useMemo, useState } from "react"
import { Search } from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import { interviews, type HistoryEntry, type JobRef } from "./service"
import { fieldClass, formatDay } from "./utils"

export function HistoryView({ jobs }: { jobs: JobRef[] }) {
  const [jobId, setJobId] = useState("")
  const [items, setItems] = useState<HistoryEntry[]>([])
  const [query, setQuery] = useState("")
  const [loadedJobId, setLoadedJobId] = useState<string>()
  const [error, setError] = useState("")
  const [attempt, retry] = useState(0)

  useEffect(() => {
    let active = true
    const route = "/history" + (jobId ? "?job_id=" + encodeURIComponent(jobId) : "")
    void interviews<HistoryEntry[]>(route).then((result) => {
      if (!active) return
      if (result.data) {
        setItems(result.data)
        setError("")
      } else setError(result.error)
      setLoadedJobId(jobId)
    })
    return () => { active = false }
  }, [jobId, attempt])

  const filtered = useMemo(() => {
    const value = query.trim().toLocaleLowerCase()
    if (!value) return items
    return items.filter((item) => [item.role, item.company, item.topic, item.question, item.answer ?? ""].join(" ").toLocaleLowerCase().includes(value))
  }, [items, query])
  const loading = loadedJobId !== jobId

  return (
    <section className="interview-history" aria-label="Interview history">
      <header className="history-heading">
        <div>
          <p className="interview-eyebrow">Your interview notebook</p>
          <h2>Questions and answers</h2>
          <p className="text-sm text-muted-foreground">Review practice answers and questions you logged from real interviews.</p>
        </div>
        <label className="grid min-w-48 gap-1.5 text-sm font-medium">
          Filter by job
          <select className={fieldClass} value={jobId} onChange={(event) => setJobId(event.target.value)}>
            <option value="">All jobs</option>
            {jobs.map((job) => <option key={job.id} value={job.id}>{[job.role, job.company].filter(Boolean).join(" · ")}</option>)}
          </select>
        </label>
      </header>
      <label className="history-search">
        <Search size={16} aria-hidden="true" />
        <input className={fieldClass} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search questions, topics or answers" aria-label="Search interview history" />
      </label>

      {loading ? (
        <div className="history-skeleton" role="status" aria-label="Loading interview history">
          <span /><span /><span />
        </div>
      ) : error ? (
        <div className="history-empty" role="alert"><p>{error}</p><Button variant="outline" onClick={() => retry((value) => value + 1)}>Try again</Button></div>
      ) : !filtered.length ? (
        <div className="history-empty">
          <h3>{items.length ? "No matching questions" : "No interview history yet"}</h3>
          <p>{items.length ? "Try another search or job filter." : "Your saved practice answers and real interview notes will appear here."}</p>
        </div>
      ) : (
        <ol className="history-list">
          {filtered.map((item) => (
            <li className="history-item" key={item.id}>
              <div className="q-head">
                <span className="badge" data-tone={item.mode === "actual" ? "amber" : ""}>{item.mode === "actual" ? "Real interview" : "Practice"}</span>
                <span className="badge" data-tone={item.kind === "behavioral" ? "violet" : ""}>{item.kind}</span>
                {item.topic && <span className="badge" data-tone="amber">{item.topic}</span>}
                <time className="history-date">{formatDay(item.created_at)}</time>
                {item.score !== null && <strong className="history-score" aria-label={`Score ${item.score} out of 5`}>{item.score}/5</strong>}
              </div>
              <p className="history-role">{[item.role, item.company].filter(Boolean).join(" · ") || "Unlinked interview"}</p>
              <h3>{item.question}</h3>
              {item.answer ? <details><summary>Review my answer</summary><p>{item.answer}</p></details> : <p className="text-sm text-muted-foreground">No answer notes saved.</p>}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
