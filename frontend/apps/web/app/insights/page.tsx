"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import {
  ArrowDownWideNarrow,
  ArrowUpRight,
  BriefcaseBusiness,
  CalendarPlus,
  ChartNoAxesCombined,
  Clock3,
  FileText,
  RefreshCw,
  Search,
  Sparkles,
  Target,
  TrendingUp,
} from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@workspace/ui/components/badge"
import { Button } from "@workspace/ui/components/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@workspace/ui/components/card"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@workspace/ui/components/dialog"
import { Input } from "@workspace/ui/components/input"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@workspace/ui/components/table"
import { createAppointment } from "@/services/appointments.service"
import type { AppointmentCreate } from "@/types"
import { PageHeader } from "../PageHeader"
import { CohortBreakdown } from "./CohortBreakdown"
import { formatDays, formatPercent, scoreTone, titleCase, verdictLabel } from "./format"
import { useJobMatch, useOverview, useRanking } from "./useInsights"
import type {
  MatchDimension,
  MatchJob,
  MatchReport,
  OverviewFilters,
  RankedJob,
} from "./types"
import "./insights.css"

const UNKNOWN_SENIORITY = "__unknown__"
type RankSort = "overall_score" | "technical" | "experience" | "seniority" | "preferences" | "coverage"

function Kpi({ label, value, detail, icon: Icon }: { label: string; value: string; detail: string; icon: typeof Target }) {
  return (
    <Card className="insight-kpi">
      <CardContent>
        <div className="insight-kpi-label"><Icon size={16} />{label}</div>
        <p className="insight-kpi-value">{value}</p>
        <p className="insight-kpi-detail">{detail}</p>
      </CardContent>
    </Card>
  )
}

function FilterSelect({
  label,
  value,
  change,
  children,
}: {
  label: string
  value: string
  change: (value: string) => void
  children: React.ReactNode
}) {
  return (
    <label className="insight-filter">
      <span>{label}</span>
      <select aria-label={label} value={value} onChange={(event) => change(event.target.value)}>
        {children}
      </select>
    </label>
  )
}

function countLabel(value: number, singular: string, plural = `${singular}s`) {
  return `${value} ${value === 1 ? singular : plural}`
}

function scoreFor(job: RankedJob, sort: RankSort) {
  if (sort === "overall_score") return job.overall_score
  return job.dimensions.find((dimension) => dimension.key === sort)?.score ?? null
}

function displayEvidence(value: unknown): string {
  if (typeof value === "string") return value
  if (value && typeof value === "object") {
    const item = value as Record<string, unknown>
    if (typeof item.label === "string") return item.label
    if (typeof item.signal === "string") {
      const signal = titleCase(item.signal)
      if (item.candidate && item.job) return `${signal}: ${String(item.candidate)} · role: ${String(item.job)}`
      return `${signal}: ${String(item.note ?? item.candidate ?? item.job ?? "No recorded preference")}`
    }
  }
  return String(value ?? "")
}

function dimensionAction(key: string, jobId: number) {
  if (key === "experience" || key === "seniority" || key === "preferences") {
    return {
      text: key === "preferences"
        ? "Review your work mode, contract and salary preferences in Profile."
        : "Complete your experience dates and seniority in Profile to improve this comparison.",
      label: "Review profile",
      href: "/profile",
    }
  }
  return {
    text: key === "coverage"
      ? "Tailor the CV to this role and keep every claim grounded in your experience."
      : "Review the missing requirements and highlight a real example when it exists.",
    label: "Open Resume Studio",
    href: `/studio?job=${jobId}`,
  }
}

function DimensionCard({ dimension, jobId }: { dimension: MatchDimension; jobId: number }) {
  const tone = scoreTone(dimension.score)
  const action = dimensionAction(dimension.key, jobId)
  return (
    <section className="match-dimension">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-medium">{dimension.label}</h3>
            <Badge variant="outline">{dimension.weight}% weight</Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">{dimension.summary}</p>
        </div>
        <span className={`match-score match-score--${tone}`} aria-label={dimension.score == null ? "Score unavailable" : `${dimension.score}%`}>
          {formatPercent(dimension.score)}
        </span>
      </div>
      <div className="match-evidence-grid">
        {!!dimension.evidence.length && (
          <div>
            <h4 className="match-evidence-title">Evidence</h4>
            <ul>{dimension.evidence.map((item, index) => <li key={index}>{displayEvidence(item)}</li>)}</ul>
          </div>
        )}
        {!!dimension.gaps.length && (
          <div>
            <h4 className="match-evidence-title">Gaps to review</h4>
            <ul>{dimension.gaps.map((item, index) => <li key={index}>{displayEvidence(item)}</li>)}</ul>
          </div>
        )}
      </div>
      {!!dimension.missing.length && (
        <ul className="match-missing">{dimension.missing.map((item) => <li key={item}>{item}</li>)}</ul>
      )}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t pt-3">
        <p className="max-w-xl text-xs text-muted-foreground">{action.text}</p>
        <Button variant="outline" size="sm" asChild>
          <Link href={action.href}>{action.label}<ArrowUpRight /></Link>
        </Button>
      </div>
    </section>
  )
}

function FollowUpDialog({ job, close }: { job: MatchJob | null; close: () => void }) {
  const [startsAt, setStartsAt] = useState(() => defaultFollowUpDate())
  const [busy, setBusy] = useState(false)
  if (!job) return null

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!job || busy) return
    setBusy(true)
    const payload: AppointmentCreate = {
      application_id: job.id,
      title: `Follow up: ${[job.company, job.job_title].filter(Boolean).join(" · ")}`.slice(0, 255),
      type: "Follow-up reminder",
      starts_at: new Date(startsAt).toISOString(),
      notes: "Review the application status and decide whether a follow-up is useful. No message will be sent.",
    }
    const result = await createAppointment(payload)
    setBusy(false)
    if (result.error) {
      toast.error(result.error)
      return
    }
    toast.success("Reminder added to your calendar")
    close()
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !busy) close() }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Plan a follow-up</DialogTitle>
          <DialogDescription>
            Add a private reminder for {job.company ? `${job.company} · ` : ""}{job.job_title}. This only adds an item to your local calendar.
          </DialogDescription>
        </DialogHeader>
        <form className="grid gap-4" onSubmit={(event) => void create(event)}>
          <label className="grid gap-1.5 text-sm">
            Reminder time
            <input type="datetime-local" required value={startsAt} onChange={(event) => setStartsAt(event.target.value)} />
          </label>
          <DialogFooter>
            <Button type="button" variant="ghost" disabled={busy} onClick={close}>Cancel</Button>
            <Button type="submit" disabled={busy || !startsAt}>{busy ? "Saving…" : "Add reminder"}<CalendarPlus /></Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function defaultFollowUpDate() {
  const date = new Date()
  date.setDate(date.getDate() + 3)
  date.setHours(10, 0, 0, 0)
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function JobMatchDialog({
  jobId,
  report,
  isLoading,
  error,
  close,
  schedule,
}: {
  jobId: number | null
  report: MatchReport | null
  isLoading: boolean
  error: string | null
  close: () => void
  schedule: (job: MatchJob) => void
}) {
  return (
    <Dialog open={jobId !== null} onOpenChange={(open) => { if (!open) close() }}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{report ? [report.job.company, report.job.job_title].filter(Boolean).join(" · ") : "Job match"}</DialogTitle>
          <DialogDescription>
            {report
              ? `${verdictLabel(report.verdict)} · ${formatPercent(report.overall_score)} overall${report.resume.name ? ` · ${report.resume.name}` : " · using profile data"}`
              : "Five weighted dimensions with profile and CV evidence."}
          </DialogDescription>
        </DialogHeader>
        {isLoading && <p role="status" className="py-8 text-center text-sm text-muted-foreground">Loading evidence…</p>}
        {error && <p role="alert" className="py-4 text-sm text-destructive">{error}</p>}
        {report && (
          <>
            {report.resume.used_profile_fallback && (
              <p className="rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">The selected CV file was unavailable, so this comparison used your profile skills instead.</p>
            )}
            <div className="grid gap-3">
              {report.dimensions.map((dimension) => <DimensionCard key={dimension.key} dimension={dimension} jobId={report.job.id} />)}
            </div>
            {!!report.missing_data.length && (
              <section className="rounded-lg border border-dashed p-3">
                <h3 className="text-sm font-medium">Improve this comparison</h3>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-muted-foreground">{report.missing_data.map((item) => <li key={item}>{item}</li>)}</ul>
              </section>
            )}
            <div className="flex flex-wrap justify-between gap-2 border-t pt-4">
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" asChild><Link href={`/studio?job=${report.job.id}`}><FileText />Tailor resume</Link></Button>
                <Button variant="outline" asChild><Link href="/applications">Open applications<ArrowUpRight /></Link></Button>
              </div>
              <Button onClick={() => schedule(report.job)}><CalendarPlus />Plan follow-up</Button>
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

export default function InsightsPage() {
  const [filters, setFilters] = useState<OverviewFilters>({})
  const [rankResumeId, setRankResumeId] = useState<number | null>(null)
  const [selectedJobId, setSelectedJobId] = useState<number | null>(null)
  const [followUpJob, setFollowUpJob] = useState<MatchJob | null>(null)
  const [rankSort, setRankSort] = useState<RankSort>("overall_score")
  const [rankQuery, setRankQuery] = useState("")
  const { data, isLoading, error, refetch } = useOverview(filters)
  const { data: ranking, isLoading: rankingLoading, error: rankingError } = useRanking(rankResumeId)
  const { data: match, isLoading: matchLoading, error: matchError } = useJobMatch(selectedJobId, rankResumeId)

  function setFilter<K extends keyof OverviewFilters>(key: K, value: OverviewFilters[K]) {
    setFilters((previous) => ({ ...previous, [key]: value }))
  }

  function clearFilters() {
    setFilters({})
  }

  const sortedJobs = useMemo(() => {
    const query = rankQuery.trim().toLowerCase()
    return [...(ranking?.jobs ?? [])]
      .filter((job) => !query || `${job.company ?? ""} ${job.job_title}`.toLowerCase().includes(query))
      .sort((left, right) => {
        const a = scoreFor(left, rankSort)
        const b = scoreFor(right, rankSort)
        if (a == null && b == null) return left.job_title.localeCompare(right.job_title)
        if (a == null) return 1
        if (b == null) return -1
        return b - a
      })
  }, [rankQuery, ranking?.jobs, rankSort])

  const activeFilterCount = Object.values(filters).filter((value) => value !== undefined && value !== null && value !== "").length
  const resumes = data?.filters.resumes ?? []

  return (
    <div className="insights-page">
      <PageHeader title="Insights" subtitle="Understand your pipeline and compare saved roles with your profile." />

      <section className="insight-filters" aria-label="Pipeline filters">
        <div className="insight-filter-heading">
          <div>
            <h2 className="font-medium">Explore your pipeline</h2>
            <p className="text-xs text-muted-foreground">Pipeline metrics exclude saved roles. Saved roles appear in the match ranking below.</p>
          </div>
          <div className="flex items-center gap-2">
            {activeFilterCount > 0 && <Badge variant="secondary">{countLabel(activeFilterCount, "filter")}</Badge>}
            <Button variant="ghost" size="sm" disabled={!activeFilterCount} onClick={clearFilters}>Clear</Button>
            <Button variant="ghost" size="icon" aria-label="Refresh insights" title="Refresh" onClick={refetch}><RefreshCw /></Button>
          </div>
        </div>
        <div className="insight-filter-grid">
          <FilterSelect label="CV version" value={filters.resume_id == null ? "" : String(filters.resume_id)} change={(value) => setFilter("resume_id", value ? Number(value) : null)}>
            <option value="">All CV versions</option>
            {resumes.map((resume) => <option key={resume.id} value={resume.id}>{resume.name} · {resume.applications}</option>)}
          </FilterSelect>
          <FilterSelect label="Platform" value={filters.platform_id == null ? "" : String(filters.platform_id)} change={(value) => setFilter("platform_id", value ? Number(value) : null)}>
            <option value="">All platforms</option>
            {(data?.filters.platforms ?? []).map((platform) => <option key={platform.id} value={platform.id}>{platform.name}</option>)}
          </FilterSelect>
          <FilterSelect label="Seniority" value={filters.seniority ?? ""} change={(value) => setFilter("seniority", value || null)}>
            <option value="">All seniority levels</option>
            {(data?.filters.seniorities ?? []).map((item) => <option key={item.seniority} value={item.seniority === "Unknown" ? UNKNOWN_SENIORITY : item.seniority}>{item.seniority}</option>)}
          </FilterSelect>
          <FilterSelect label="Technology" value={filters.technology ?? ""} change={(value) => setFilter("technology", value || null)}>
            <option value="">All technologies</option>
            {(data?.filters.technologies ?? []).map((item) => <option key={item.technology} value={item.technology}>{titleCase(item.technology)}</option>)}
          </FilterSelect>
          <FilterSelect label="Application status" value={filters.status ?? ""} change={(value) => setFilter("status", value || null)}>
            <option value="">All statuses</option>
            {(data?.filters.statuses ?? []).filter((status) => status !== "saved").map((status) => <option key={status} value={status}>{titleCase(status)}</option>)}
          </FilterSelect>
        </div>
      </section>

      {error && <p className="insight-error" role="alert">{error} <Button variant="ghost" size="sm" onClick={refetch}>Retry</Button></p>}
      {isLoading && !data ? <p role="status" className="py-12 text-center text-sm text-muted-foreground">Loading your pipeline…</p> : data ? (
        <>
          <section className="insight-kpis" aria-label="Pipeline summary">
            <Kpi icon={BriefcaseBusiness} label="Applications" value={String(data.summary.total_applications)} detail={`${countLabel(data.summary.total_saved, "saved role")} ranked separately`} />
            <Kpi icon={TrendingUp} label="Response rate" value={formatPercent(data.summary.response_rate)} detail={`${data.summary.responses} of ${countLabel(data.summary.sample_size, "application")} received a reply`} />
            <Kpi icon={ChartNoAxesCombined} label="Interview rate" value={formatPercent(data.summary.interview_rate)} detail={`${countLabel(data.summary.interviews, "application")} reached an interview or offer`} />
            <Kpi icon={Sparkles} label="Offer rate" value={formatPercent(data.summary.offer_rate)} detail={`${countLabel(data.summary.offers, "offer")} recorded`} />
            <Kpi icon={Clock3} label="First response" value={data.summary.avg_days_to_response == null ? "—" : formatDays(data.summary.avg_days_to_response)} detail={data.summary.avg_days_to_response == null ? "No reply time recorded" : "Average time among replied applications"} />
          </section>

          <details className="insight-definition">
            <summary>Rate definitions</summary>
            <p>{data.definitions.response} {data.definitions.interview} {data.definitions.sample_size}</p>
          </details>

          <CohortBreakdown data={data} filters={filters} onDrill={(patch) => setFilters((previous) => ({ ...previous, ...patch }))} />

          <section className="insight-two-column">
            <Card>
              <CardHeader>
                <CardTitle><Clock3 />Time between stages</CardTitle>
                <CardDescription>Average days between recorded stage changes in this filtered pipeline.</CardDescription>
              </CardHeader>
              <CardContent>
                {data.stage_duration.length ? (
                  <div className="insight-bars" aria-label="Average time by stage">
                    {data.stage_duration.map((stage) => {
                      const maximum = Math.max(1, ...data.stage_duration.map((item) => item.avg_days))
                      return (
                        <div key={stage.stage} className="insight-bar-row">
                          <span className="truncate">{stage.stage}</span>
                          <span className="insight-bar-track"><span style={{ width: `${Math.min(100, stage.avg_days / maximum * 100)}%` }} /></span>
                          <strong className="tabular-nums">{formatDays(stage.avg_days)}</strong>
                          <small className="text-muted-foreground">n={stage.sample_size}</small>
                        </div>
                      )
                    })}
                  </div>
                ) : <p className="text-sm text-muted-foreground">Record more stage changes to compare timing.</p>}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle><Target />Skills in saved roles</CardTitle>
                <CardDescription>Demand across job descriptions in your saved list, ranked by number of postings.</CardDescription>
              </CardHeader>
              <CardContent>
                {data.skills_demand.length ? (
                  <div className="insight-bars">
                    {data.skills_demand.slice(0, 12).map((skill) => {
                      const maximum = Math.max(1, ...data.skills_demand.map((item) => item.postings))
                      return (
                        <div key={skill.skill} className="insight-bar-row">
                          <span className="truncate">{titleCase(skill.skill)}</span>
                          <span className="insight-bar-track"><span style={{ width: `${skill.postings / maximum * 100}%` }} /></span>
                          <strong className="tabular-nums">{skill.postings}</strong>
                          <small className="text-muted-foreground">{skill.postings === 1 ? "role" : "roles"}</small>
                        </div>
                      )
                    })}
                  </div>
                ) : <p className="text-sm text-muted-foreground">Save roles with job descriptions to see the most requested skills.</p>}
              </CardContent>
            </Card>
          </section>
        </>
      ) : null}

      <section className="insight-ranking" aria-labelledby="ranking-title">
        <div className="insight-section-heading">
          <div>
            <h2 id="ranking-title">Saved role match ranking</h2>
            <p>Compare five dimensions against your profile and selected CV. This is a fit estimate, not a hiring prediction.</p>
          </div>
          <Button variant="outline" asChild><Link href="/applications">Manage saved roles<ArrowUpRight /></Link></Button>
        </div>
        {ranking?.resume.used_profile_fallback && (
          <p className="mb-3 rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
            {ranking.resume.id ? `“${ranking.resume.name}” could not be read; the ranking uses profile skills.` : "No CV version selected; the ranking uses profile skills."}
          </p>
        )}
        <div className="insight-ranking-controls">
          <label className="relative min-w-48 flex-1">
            <Search size={15} className="absolute top-1/2 left-3 -translate-y-1/2 text-muted-foreground" />
            <Input aria-label="Search ranked roles" className="pl-9" placeholder="Search saved roles" value={rankQuery} onChange={(event) => setRankQuery(event.target.value)} />
          </label>
          <label className="insight-filter">
            <span>Compare with CV</span>
            <select aria-label="CV for match ranking" value={rankResumeId ?? ""} onChange={(event) => setRankResumeId(event.target.value ? Number(event.target.value) : null)}>
              <option value="">Use profile skills</option>
              {resumes.map((resume) => <option key={resume.id} value={resume.id}>{resume.name}</option>)}
            </select>
          </label>
          <label className="insight-filter">
            <span>Sort ranking</span>
            <select value={rankSort} onChange={(event) => setRankSort(event.target.value as RankSort)}>
              <option value="overall_score">Overall match</option>
              <option value="technical">Technical</option>
              <option value="experience">Experience</option>
              <option value="seniority">Seniority</option>
              <option value="preferences">Preferences</option>
              <option value="coverage">CV coverage</option>
            </select>
          </label>
          <span className="inline-flex items-center gap-1 text-xs text-muted-foreground"><ArrowDownWideNarrow size={14} />{countLabel(ranking?.count ?? 0, "role ranked", "roles ranked")}</span>
        </div>
        {rankingError && <p role="alert" className="insight-error">{rankingError}</p>}
        {rankingLoading && !ranking ? <p role="status" className="py-8 text-center text-sm text-muted-foreground">Scoring saved roles…</p> : ranking && !sortedJobs.length ? (
          <p className="rounded-lg border p-6 text-sm text-muted-foreground">No saved roles with descriptions match this search. Add a job description to get a comparison.</p>
        ) : ranking ? (
          <div className="insight-table-wrap">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Role</TableHead>
                  <TableHead>Company</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Overall</TableHead>
                  <TableHead className="text-right">Technical</TableHead>
                  <TableHead className="text-right">Experience</TableHead>
                  <TableHead className="text-right">Senior.</TableHead>
                  <TableHead className="text-right">Preferences</TableHead>
                  <TableHead className="text-right">CV</TableHead>
                  <TableHead><span className="sr-only">Details</span></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {sortedJobs.map((job) => (
                  <TableRow key={job.id}>
                    <TableCell className="font-medium">{job.job_title}</TableCell>
                    <TableCell>{job.company ?? "—"}</TableCell>
                    <TableCell><Badge variant="secondary">{titleCase(job.status)}</Badge></TableCell>
                    <TableCell className="text-right"><ScoreValue value={job.overall_score} /></TableCell>
                    {(["technical", "experience", "seniority", "preferences", "coverage"] as const).map((key) => (
                      <TableCell key={key} className="text-right tabular-nums">{formatPercent(job.dimensions.find((dimension) => dimension.key === key)?.score)}</TableCell>
                    ))}
                    <TableCell><Button variant="link" size="sm" onClick={() => setSelectedJobId(job.id)}>Evidence</Button></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ) : null}
      </section>

      <JobMatchDialog
        jobId={selectedJobId}
        report={match}
        isLoading={matchLoading}
        error={matchError}
        close={() => setSelectedJobId(null)}
        schedule={setFollowUpJob}
      />
      <FollowUpDialog job={followUpJob} close={() => setFollowUpJob(null)} />
    </div>
  )
}

function ScoreValue({ value }: { value: number | null }) {
  return <span className={`match-score match-score--${scoreTone(value)}`}>{formatPercent(value)}</span>
}
