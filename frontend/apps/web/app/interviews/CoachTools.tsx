"use client"

import { useState, type FormEvent } from "react"
import { Copy, MessageSquareText, Send, Sparkles } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@workspace/ui/components/button"
import { interviews, type Choice, type FollowupResult, type JobRef, type ProviderOption, type SalaryResult, type StarResult } from "./service"
import { fieldClass, modelPayload } from "./utils"
import { ModelButton } from "./ModelButton"
import { ModelDialog } from "./ModelDialog"

type Tool = "star" | "salary" | "followup"

async function copyText(value: string) {
  try {
    await navigator.clipboard.writeText(value)
    toast.success("Copied to clipboard")
  } catch {
    toast.error("Clipboard access is unavailable. Select and copy the text instead.")
  }
}

function JobFields({ jobs, jobId, setJobId, role, setRole, company, setCompany }: {
  jobs: JobRef[]
  jobId: string
  setJobId: (value: string) => void
  role: string
  setRole: (value: string) => void
  company: string
  setCompany: (value: string) => void
}) {
  const selected = jobs.find((job) => String(job.id) === jobId)
  return (
    <>
      <label className="grid gap-1.5 text-sm font-medium">
        Target job
        <select className={fieldClass} value={jobId} onChange={(event) => setJobId(event.target.value)}>
          <option value="">Enter details manually</option>
          {jobs.map((job) => <option key={job.id} value={job.id}>{[job.role, job.company].filter(Boolean).join(" · ")}</option>)}
        </select>
      </label>
      {!selected && (
        <div className="form-grid">
          <label className="grid gap-1.5 text-sm font-medium">Role<input className={fieldClass} maxLength={255} value={role} onChange={(event) => setRole(event.target.value)} placeholder="Software Engineer" /></label>
          <label className="grid gap-1.5 text-sm font-medium">Company<input className={fieldClass} maxLength={255} value={company} onChange={(event) => setCompany(event.target.value)} placeholder="Company name" /></label>
        </div>
      )}
    </>
  )
}

export function CoachTools({ jobs, providers, choice, onChoice }: {
  jobs: JobRef[]
  providers: ProviderOption[]
  choice: Choice
  onChoice: (value: Choice) => void
}) {
  const [tool, setTool] = useState<Tool>("star")
  const [modelOpen, setModelOpen] = useState(false)
  const [question, setQuestion] = useState("")
  const [star, setStar] = useState<StarResult>()
  const [starAnswer, setStarAnswer] = useState("")
  const [salaryResult, setSalaryResult] = useState<SalaryResult>()
  const [salaryScript, setSalaryScript] = useState("")
  const [followup, setFollowup] = useState<FollowupResult>()
  const [subject, setSubject] = useState("")
  const [body, setBody] = useState("")
  const [jobId, setJobId] = useState("")
  const [role, setRole] = useState("")
  const [company, setCompany] = useState("")
  const [offer, setOffer] = useState("")
  const [followupKind, setFollowupKind] = useState<"thank_you" | "check_in">("thank_you")
  const [busy, setBusy] = useState(false)

  async function prepare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!question.trim()) return
    setBusy(true)
    const result = await interviews<StarResult>("/prepare", { question: question.trim(), ...modelPayload(choice) })
    setBusy(false)
    if (!result.data) return toast.error(result.error)
    setStar(result.data)
    setStarAnswer(result.data.answer)
  }

  async function simulateSalary(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    const result = await interviews<SalaryResult>("/salary", {
      ...(jobId ? { application_id: Number(jobId) } : { role: role.trim(), company: company.trim() }),
      offer: offer.trim(),
      ...modelPayload(choice),
    })
    setBusy(false)
    if (!result.data) return toast.error(result.error)
    setSalaryResult(result.data)
    setSalaryScript(result.data.script)
  }

  async function writeFollowup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    const result = await interviews<FollowupResult>("/followup", {
      ...(jobId ? { application_id: Number(jobId) } : { role: role.trim(), company: company.trim() }),
      kind: followupKind,
      ...modelPayload(choice),
    })
    setBusy(false)
    if (!result.data) return toast.error(result.error)
    setFollowup(result.data)
    setSubject(result.data.subject)
    setBody(result.data.body)
  }

  return (
    <div className="coach-workspace">
      {modelOpen && <ModelDialog providers={providers} value={choice} onSelect={(value) => { onChoice(value); setModelOpen(false) }} onClose={() => setModelOpen(false)} />}
      <section className="coach-tools-nav" aria-label="Coaching tools">
        <div>
          <p className="interview-eyebrow">Practice with purpose</p>
          <h2>Coaching tools</h2>
          <p className="text-sm text-muted-foreground">Build a behavioral story, rehearse a salary conversation or prepare a follow-up.</p>
        </div>
        <ModelButton choice={choice} onClick={() => setModelOpen(true)} disabled={busy} />
        <nav className="coach-tabs" role="group" aria-label="Choose a coaching tool">
          <button type="button" aria-pressed={tool === "star"} onClick={() => setTool("star")}><Sparkles /> STAR answer</button>
          <button type="button" aria-pressed={tool === "salary"} onClick={() => setTool("salary")}><MessageSquareText /> Salary practice</button>
          <button type="button" aria-pressed={tool === "followup"} onClick={() => setTool("followup")}><Send /> Follow-up</button>
        </nav>
      </section>

      {tool === "star" ? (
        <section className="coach-tool-card">
          <div className="tool-intro"><span className="tool-number">01</span><div><h3>Prepare a STAR story</h3><p>Get a starting point based on real experience in your Profile. Review the facts and add the details only you know.</p></div></div>
          <form className="coach-form" onSubmit={prepare}>
            <label className="grid gap-1.5 text-sm font-medium">
              Interview question
              <textarea className={fieldClass} rows={3} maxLength={2000} required value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Tell me about a time you solved a difficult problem." />
            </label>
            <div className="answer-row"><Button disabled={busy || !question.trim()}><Sparkles /> Build my answer</Button></div>
          </form>
          {star && (
            <div className="coach-result">
              <div className="result-heading"><div><h3>Draft answer</h3><small>Source: {star.source}</small></div><Button size="sm" variant="outline" onClick={() => void copyText(starAnswer)}><Copy /> Copy</Button></div>
              <div className="star-steps" aria-label="STAR structure"><span><b>S</b>ituation</span><span><b>T</b>ask</span><span><b>A</b>ction</span><span><b>R</b>esult</span></div>
              <textarea className={fieldClass} rows={9} maxLength={12_000} value={starAnswer} onChange={(event) => setStarAnswer(event.target.value)} aria-label="Editable STAR answer" />
              <p className="coach-tip">Delivery tip · {star.tip}</p>
              <p className="coach-disclaimer">Check every detail against your experience before using this answer.</p>
            </div>
          )}
        </section>
      ) : tool === "salary" ? (
        <section className="coach-tool-card">
          <div className="tool-intro"><span className="tool-number">02</span><div><h3>Salary negotiation simulation</h3><p>Practice the conversation with an offer, your priorities and the target role.</p></div></div>
          <form className="coach-form" onSubmit={simulateSalary}>
            <JobFields jobs={jobs} jobId={jobId} setJobId={setJobId} role={role} setRole={setRole} company={company} setCompany={setCompany} />
            <label className="grid gap-1.5 text-sm font-medium">
              Offer and priorities
              <textarea className={fieldClass} rows={4} maxLength={4000} value={offer} onChange={(event) => setOffer(event.target.value)} placeholder="Base salary, currency, bonus, benefits, location, flexibility or what matters most to you." />
            </label>
            <div className="answer-row"><Button disabled={busy}><Sparkles /> Run simulation</Button></div>
          </form>
          {salaryResult && (
            <div className="coach-result">
              <div className="result-heading"><div><h3>Negotiation plan</h3><small>Source: {salaryResult.source}</small></div><Button size="sm" variant="outline" onClick={() => void copyText(salaryScript)}><Copy /> Copy script</Button></div>
              <div className="salary-range"><small>Range to research</small><p>{salaryResult.range}</p></div>
              <label className="grid gap-1.5 text-sm font-medium">Practice script<textarea className={fieldClass} rows={5} maxLength={4000} value={salaryScript} onChange={(event) => setSalaryScript(event.target.value)} /></label>
              <p className="coach-tip">Negotiation tips · {salaryResult.tips}</p>
              <p className="coach-disclaimer">Treat salary ranges as a starting point for local market research, not a verified benchmark.</p>
            </div>
          )}
        </section>
      ) : (
        <section className="coach-tool-card">
          <div className="tool-intro"><span className="tool-number">03</span><div><h3>Draft a follow-up</h3><p>Write a concise thank-you note or a polite check-in. Review and personalize it before sending.</p></div></div>
          <form className="coach-form" onSubmit={writeFollowup}>
            <JobFields jobs={jobs} jobId={jobId} setJobId={setJobId} role={role} setRole={setRole} company={company} setCompany={setCompany} />
            <label className="grid gap-1.5 text-sm font-medium">Message type<select className={fieldClass} value={followupKind} onChange={(event) => setFollowupKind(event.target.value as "thank_you" | "check_in")}><option value="thank_you">Thank-you note</option><option value="check_in">Application check-in</option></select></label>
            <div className="answer-row"><Button disabled={busy}><Sparkles /> Draft follow-up</Button></div>
          </form>
          {followup && (
            <div className="coach-result">
              <div className="result-heading"><div><h3>Review your draft</h3><small>Source: {followup.source} · Not sent</small></div><Button size="sm" variant="outline" onClick={() => void copyText(`Subject: ${subject}\n\n${body}`)}><Copy /> Copy email</Button></div>
              <label className="grid gap-1.5 text-sm font-medium">Subject<input className={fieldClass} maxLength={200} value={subject} onChange={(event) => setSubject(event.target.value)} /></label>
              <label className="grid gap-1.5 text-sm font-medium">Message<textarea className={fieldClass} rows={9} maxLength={6000} value={body} onChange={(event) => setBody(event.target.value)} /></label>
            </div>
          )}
        </section>
      )}
    </div>
  )
}
