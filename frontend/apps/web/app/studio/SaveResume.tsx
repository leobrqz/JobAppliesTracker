import { useEffect, useState } from "react"
import Link from "next/link"
import { Check, FileText } from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogHeader,
  DialogFooter,
} from "@workspace/ui/components/dialog"
import { studio } from "@/services/studio.service"
import { getApplications } from "@/services/applications.service"
import { getResumes } from "@/services/resumes.service"
import type { ApplicationResponse, ResumeResponse } from "@/types"

type Props = {
  cv: string
  name: string
  format: string
  template: string
  jobId: number
  close: () => void
}
type Saved = { name: string; id: number; job_id: number | null }
export function SaveResume({
  cv,
  name,
  format,
  template,
  jobId,
  close,
}: Props) {
  const [title, rename] = useState(name)
  const [jobs, setJobs] = useState<ApplicationResponse[]>([])
  const [library, setLibrary] = useState<ResumeResponse[]>([])
  const [target, choose] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [saved, setSaved] = useState<Saved>()
  useEffect(() => {
    let active = true
    void Promise.all([getApplications({ archived: false }), getResumes()]).then(
      ([a, r]) => {
        if (!active) return
        setJobs(a.data ?? [])
        setLibrary(r.data ?? [])
        if (a.error || r.error)
          setError(
            "Could not load job links. You can still save to your profile."
          )
      }
    )
    return () => {
      active = false
    }
  }, [])
  const job = jobs.find((j) => j.id === target)
  const current = library.find((r) => r.id === job?.resume_id)
  async function submit() {
    setBusy(true)
    const result = await studio<Saved>("save", {
      cv,
      name: title.trim(),
      format,
      template,
      job_id: job?.id,
      previous_id: job?.resume_id,
    })
    setBusy(false)
    if (result.data) setSaved(result.data)
    else setError(result.error)
  }
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) close()
      }}
    >
      <DialogContent className="studio sm:max-w-md">
        <DialogHeader>
          <DialogTitle>
            {saved ? "Saved to profile" : "Save resume"}
          </DialogTitle>
        </DialogHeader>
        {saved ? (
          <>
            <div className="flex items-center gap-2 wrap-anywhere">
              <Check className="text-primary" size={18} />
              {saved.name}
            </div>
            {job && (
              <p className="text-sm text-muted-foreground">
                Linked to {job.job_title} {job.company && " · " + job.company}
              </p>
            )}
            <DialogFooter>
              <Button variant="outline" asChild>
                <Link target="_blank" href={"/assistant?resume=" + saved.id}>
                  Ask about this resume
                </Link>
              </Button>
              <Button onClick={close}>Done</Button>
            </DialogFooter>
          </>
        ) : (
          <>
            <label className="grid gap-2 font-medium">
              Resume name
              <div className="flex items-center gap-2">
                <input
                  autoFocus
                  maxLength={160}
                  className="flex-1 font-normal"
                  value={title}
                  onChange={(e) => rename(e.target.value)}
                />
                <span className="text-muted-foreground">.{format}</span>
              </div>
            </label>
            <label className="grid gap-2 font-medium">
              Link to job
              <select
                className="w-full font-normal"
                value={target}
                onChange={(e) => choose(Number(e.target.value))}
              >
                <option value={0}>Profile only</option>
                {[...jobs]
                  .sort(
                    (a, b) => Number(b.id === jobId) - Number(a.id === jobId)
                  )
                  .map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.id === jobId ? "Current · " : ""}
                      {[j.job_title, j.company].filter(Boolean).join(" · ")} (#
                      {j.id})
                    </option>
                  ))}
              </select>
            </label>
            {job && (
              <div className="grid gap-1 text-sm text-muted-foreground">
                <p>
                  {job.status === "saved"
                    ? "Planned resume. This job will stay saved."
                    : "Records the resume used for this application."}
                </p>
                {job.resume_id && (
                  <p className="wrap-anywhere">
                    Replaces the link to{" "}
                    {current?.name ?? "resume #" + job.resume_id}. Both files
                    stay in your profile.
                  </p>
                )}
              </div>
            )}
            {error && (
              <p role="alert" className="text-destructive">
                {error}
              </p>
            )}
            <DialogFooter>
              <Button disabled={busy} variant="ghost" onClick={close}>
                Cancel
              </Button>
              <Button disabled={busy || !title.trim()} onClick={submit}>
                <FileText />
                {busy ? "Saving…" : job ? "Save & link" : "Save version"}
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
