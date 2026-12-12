"use client"

import { useState } from "react"
import { AlertTriangle, Copy, Link2, Loader2 } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@workspace/ui/components/badge"
import { Button } from "@workspace/ui/components/button"
import { Checkbox } from "@workspace/ui/components/checkbox"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@workspace/ui/components/dialog"
import { Input } from "@workspace/ui/components/input"
import { Label } from "@workspace/ui/components/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@workspace/ui/components/select"
import { Textarea } from "@workspace/ui/components/textarea"
import { useCompanies } from "@/hooks/useCompanies"
import { usePlatforms } from "@/hooks/usePlatforms"
import { useStages } from "@/hooks/useStages"
import {
  CONTRACT_SUGGESTIONS,
  STAGE_OPTIONS as DEFAULT_STAGE_OPTIONS,
  STATUS_LABELS,
  WORK_MODE_LABELS,
  WORK_MODE_OPTIONS,
} from "@/lib/application-options"
import { PAY_PERIODS, type PayPeriod } from "@/lib/compensation-display"
import { todayDateValue } from "@/lib/datetime-local"
import { createApplication } from "@/services/applications.service"
import { previewJobUrl } from "@/services/job-capture.service"
import type { ApplicationCreateInput, JobCapturePreview } from "@/types"

const NO_WORK_MODE = "__none__"

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  onSuccess: () => void
}

interface FormState {
  job_title: string
  company: string
  platform_id: string
  status: string
  current_stage: string
  work_mode: string
  contract_type: string
  seniority: string
  salary: string
  salary_currency: string
  pay_period: string
  applied_at: string
}

const EMPTY_FORM: FormState = {
  job_title: "",
  company: "",
  platform_id: "",
  status: "saved",
  current_stage: "application",
  work_mode: "",
  contract_type: "",
  seniority: "",
  salary: "",
  salary_currency: "",
  pay_period: "",
  applied_at: "",
}

export function JobCaptureDialog({ open, onOpenChange, onSuccess }: Props) {
  const { data: platforms } = usePlatforms()
  const { data: companies } = useCompanies()
  const { data: stages } = useStages()
  const stageOptions = stages.length > 0 ? stages.map((stage) => stage.name) : [...DEFAULT_STAGE_OPTIONS]

  const [url, setUrl] = useState("")
  const [isAnalyzing, setIsAnalyzing] = useState(false)
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [preview, setPreview] = useState<JobCapturePreview | null>(null)
  const [form, setForm] = useState<FormState>(EMPTY_FORM)
  const [description, setDescription] = useState("")
  const [confirmDuplicate, setConfirmDuplicate] = useState(false)

  function reset() {
    setUrl("")
    setError(null)
    setPreview(null)
    setForm(EMPTY_FORM)
    setDescription("")
    setConfirmDuplicate(false)
    setIsAnalyzing(false)
    setIsSaving(false)
  }

  function update(patch: Partial<FormState>) {
    setForm((current) => ({ ...current, ...patch }))
  }

  async function handleAnalyze() {
    if (!url.trim()) {
      setError("Paste the job posting URL first")
      return
    }
    setIsAnalyzing(true)
    setError(null)
    setPreview(null)
    setConfirmDuplicate(false)
    const result = await previewJobUrl({ url: url.trim() })
    setIsAnalyzing(false)
    if (result.error !== null) {
      setError(result.error)
      return
    }
    const captured = result.data
    const suggestedPlatform =
      captured.fields.platform_id != null
        ? String(captured.fields.platform_id)
        : String(platforms.find((platform) => platform.name.toLowerCase() === "direct")?.id ?? platforms[0]?.id ?? "")
    setPreview(captured)
    setDescription(captured.description ?? "")
    setForm({
      job_title: captured.fields.job_title ?? "",
      company: captured.fields.company ?? "",
      platform_id: suggestedPlatform,
      status: captured.fields.status || "saved",
      current_stage: captured.fields.current_stage || "application",
      work_mode: captured.fields.work_mode ?? "",
      contract_type: captured.fields.contract_type ?? "",
      seniority: captured.fields.seniority ?? "",
      salary: captured.fields.salary != null ? String(captured.fields.salary) : "",
      salary_currency: captured.fields.salary_currency ?? "",
      pay_period: captured.fields.pay_period ?? "",
      applied_at: todayDateValue(),
    })
  }

  async function handleCopyDescription() {
    if (!description.trim()) return
    try {
      await navigator.clipboard.writeText(description)
      toast.success("Job description copied")
    } catch {
      toast.error("Could not copy the description")
    }
  }

  async function handleSave() {
    if (!preview) return
    if (!form.job_title.trim()) {
      setError("The job title is required")
      return
    }
    if (!form.platform_id) {
      setError("Choose a platform")
      return
    }
    if (form.salary.trim() && (!form.salary_currency.trim() || !form.pay_period)) {
      setError("Salary needs a currency and a pay period")
      return
    }
    if (preview.duplicates.length > 0 && !confirmDuplicate) {
      setError("Review the possible duplicates and confirm before saving")
      return
    }
    const company = form.company.trim()
    const matchingCompany = companies.find(
      (item) => item.name.trim().toLowerCase() === company.toLowerCase(),
    )
    const payload: ApplicationCreateInput = {
      platform_id: Number(form.platform_id),
      job_title: form.job_title.trim(),
      company: company || undefined,
      company_id: matchingCompany?.id,
      work_mode: (form.work_mode || undefined) as ApplicationCreateInput["work_mode"],
      contract_type: form.contract_type.trim() || undefined,
      seniority: form.seniority.trim() || undefined,
      application_url: preview.final_url,
      job_description: description.trim() || undefined,
      current_stage: form.current_stage,
      status: form.status,
      applied_at: form.applied_at || todayDateValue(),
      salary: form.salary.trim() || undefined,
      salary_currency: form.salary_currency.trim().toUpperCase() || undefined,
      pay_period: (form.pay_period || undefined) as PayPeriod | undefined,
    }
    setIsSaving(true)
    setError(null)
    const result = await createApplication(payload)
    setIsSaving(false)
    if (result.error !== null) {
      setError(result.error)
      return
    }
    toast.success("Job captured")
    onSuccess()
    onOpenChange(false)
    reset()
  }

  function handleOpenChange(next: boolean) {
    if (!next && !isSaving) reset()
    onOpenChange(next)
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="max-h-[min(92vh,780px)] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Link2 className="size-5" />
            Quick capture from URL
          </DialogTitle>
        </DialogHeader>

        <div className="space-y-2">
          <Label htmlFor="capture-url">Job posting URL</Label>
          <div className="flex gap-2">
            <Input
              id="capture-url"
              type="url"
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              placeholder="https://company.example/jobs/123"
              onKeyDown={(event) => {
                if (event.key === "Enter" && !isAnalyzing) handleAnalyze()
              }}
            />
            <Button type="button" variant="outline" onClick={handleAnalyze} disabled={isAnalyzing}>
              {isAnalyzing ? <Loader2 className="animate-spin" data-icon="inline-start" /> : null}
              {isAnalyzing ? "Analyzing…" : "Analyze"}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            Only public http/https pages are fetched. Fields stay editable before saving.
          </p>
        </div>

        {error ? (
          <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-2 text-sm text-destructive">
            {error}
          </p>
        ) : null}

        {preview ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <Badge variant="outline">{preview.source}</Badge>
              <span className="break-all">{preview.final_url}</span>
            </div>

            {preview.duplicates.length > 0 ? (
              <div className="space-y-2 rounded-md border border-amber-500/50 bg-amber-500/10 p-3">
                <p className="flex items-center gap-2 text-sm font-medium">
                  <AlertTriangle className="size-4" />
                  Possible duplicate{preview.duplicates.length > 1 ? "s" : ""}
                </p>
                <ul className="space-y-1 text-xs">
                  {preview.duplicates.map((item) => (
                    <li key={`${item.application_id}-${item.match_type}`}>
                      #{item.application_id} {item.job_title}
                      {item.company ? ` · ${item.company}` : ""}
                      {item.match_type === "url" ? " · same URL" : " · same company and role"}
                      {item.archived ? " · archived" : ""}
                    </li>
                  ))}
                </ul>
                <label className="flex items-center gap-2 text-xs">
                  <Checkbox
                    checked={confirmDuplicate}
                    onCheckedChange={(checked) => setConfirmDuplicate(checked === true)}
                  />
                  I reviewed these and want to save anyway
                </label>
              </div>
            ) : null}

            {preview.warnings.length > 0 ? (
              <ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">
                {preview.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            ) : null}

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1 sm:col-span-2">
                <Label htmlFor="capture-title">Job title</Label>
                <Input
                  id="capture-title"
                  value={form.job_title}
                  onChange={(event) => update({ job_title: event.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="capture-company">Company</Label>
                <Input
                  id="capture-company"
                  value={form.company}
                  onChange={(event) => update({ company: event.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label>Platform</Label>
                <Select value={form.platform_id} onValueChange={(value) => update({ platform_id: value })}>
                  <SelectTrigger>
                    <SelectValue placeholder="Choose a platform" />
                  </SelectTrigger>
                  <SelectContent>
                    {platforms.map((platform) => (
                      <SelectItem key={platform.id} value={String(platform.id)}>
                        {platform.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label>Status</Label>
                <Select value={form.status} onValueChange={(value) => update({ status: value })}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="saved">{STATUS_LABELS.saved}</SelectItem>
                    <SelectItem value="active">{STATUS_LABELS.active}</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label>Stage</Label>
                <Select value={form.current_stage} onValueChange={(value) => update({ current_stage: value })}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {stageOptions.map((stage) => (
                      <SelectItem key={stage} value={stage}>
                        {stage}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label>Work mode</Label>
                <Select
                  value={form.work_mode || NO_WORK_MODE}
                  onValueChange={(value) => update({ work_mode: value === NO_WORK_MODE ? "" : value })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={NO_WORK_MODE}>Not set</SelectItem>
                    {WORK_MODE_OPTIONS.map((mode) => (
                      <SelectItem key={mode} value={mode}>
                        {WORK_MODE_LABELS[mode]}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="capture-contract">Contract</Label>
                <Input
                  id="capture-contract"
                  list="capture-contract-options"
                  value={form.contract_type}
                  onChange={(event) => update({ contract_type: event.target.value })}
                />
                <datalist id="capture-contract-options">
                  {CONTRACT_SUGGESTIONS.map((item) => (
                    <option key={item} value={item} />
                  ))}
                </datalist>
              </div>
              <div className="space-y-1">
                <Label htmlFor="capture-seniority">Seniority</Label>
                <Input
                  id="capture-seniority"
                  value={form.seniority}
                  onChange={(event) => update({ seniority: event.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="capture-salary">Salary</Label>
                <Input
                  id="capture-salary"
                  inputMode="decimal"
                  value={form.salary}
                  onChange={(event) => update({ salary: event.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="capture-currency">Currency</Label>
                <Input
                  id="capture-currency"
                  maxLength={3}
                  value={form.salary_currency}
                  onChange={(event) => update({ salary_currency: event.target.value.toUpperCase() })}
                  placeholder="BRL"
                />
              </div>
              <div className="space-y-1">
                <Label>Pay period</Label>
                <Select
                  value={form.pay_period || "__none__"}
                  onValueChange={(value) => update({ pay_period: value === "__none__" ? "" : value })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="__none__">Not set</SelectItem>
                    {PAY_PERIODS.map((period) => (
                      <SelectItem key={period.value} value={period.value}>
                        {period.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="capture-date">Saved / applied on</Label>
                <Input
                  id="capture-date"
                  type="date"
                  value={form.applied_at}
                  onChange={(event) => update({ applied_at: event.target.value })}
                />
              </div>
            </div>

            <div className="space-y-1">
              <div className="flex items-center justify-between gap-2">
                <Label htmlFor="capture-description">Job description</Label>
                <Button type="button" variant="outline" size="sm" onClick={handleCopyDescription}>
                  <Copy data-icon="inline-start" />
                  Copy
                </Button>
              </div>
              <Textarea
                id="capture-description"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                className="min-h-40 max-h-72"
              />
            </div>
          </div>
        ) : null}

        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => handleOpenChange(false)} disabled={isSaving}>
            Cancel
          </Button>
          <Button type="button" onClick={handleSave} disabled={!preview || isSaving}>
            {isSaving ? <Loader2 className="animate-spin" data-icon="inline-start" /> : null}
            {isSaving ? "Saving…" : "Save job"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
