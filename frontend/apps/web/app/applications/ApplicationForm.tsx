"use client"

import { useEffect, useMemo, useRef, useState } from "react"
import { useForm } from "react-hook-form"
import { toast } from "sonner"
import { Button } from "@workspace/ui/components/button"
import {
  Command,
  CommandGroup,
  CommandItem,
  CommandList,
} from "@workspace/ui/components/command"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogDescription,
  DialogTitle,
} from "@workspace/ui/components/dialog"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
  FieldTitle,
} from "@workspace/ui/components/field"
import { Input } from "@workspace/ui/components/input"
import { Label } from "@workspace/ui/components/label"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@workspace/ui/components/popover"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@workspace/ui/components/select"
import { Textarea } from "@workspace/ui/components/textarea"
import { useCompanies } from "@/hooks/useCompanies"
import { usePlatforms } from "@/hooks/usePlatforms"
import { useResumeMap } from "@/hooks/useResumeMap"
import { useStages } from "@/hooks/useStages"
import {
  CONTRACT_SUGGESTIONS,
  STAGE_OPTIONS as DEFAULT_STAGE_OPTIONS,
  STATUS_LABELS,
  STATUS_OPTIONS,
  WORK_MODE_LABELS,
  WORK_MODE_OPTIONS,
} from "@/lib/application-options"
import {
  CURATED_CURRENCY_CODES,
  NO_CURRENCY,
  NO_PAY_PERIOD,
  PAY_PERIODS,
  type PayPeriod,
} from "@/lib/compensation-display"
import { todayDateValue } from "@/lib/datetime-local"
import {
  createApplication,
  updateApplication,
} from "@/services/applications.service"
import type {
  ApplicationCreateInput,
  ApplicationResponse,
  ApplicationUpdateInput,
  CompanyResponse,
  JobPlatformResponse,
} from "@/types"

const NO_RESUME_VALUE = "__none__"
const NO_WORK_MODE = "__none__"

interface FormValues {
  platform_id: string
  job_title: string
  salary: string
  salary_currency: string
  pay_period: string
  seniority: string
  contract_type: string
  work_mode: string
  application_url: string
  job_description: string
  current_stage: string
  status: string
  applied_at: string
  resume_id: string
}

interface Props {
  selectedApplication: ApplicationResponse | null
  open: boolean
  onOpenChange: (open: boolean) => void
  onSuccess: () => void
  initialStatus?: "saved" | "active"
}

export function ApplicationForm({
  selectedApplication,
  open,
  onOpenChange,
  onSuccess,
  initialStatus = "active",
}: Props) {
  const isEdit = selectedApplication !== null
  const { data: platforms } = usePlatforms()
  const { data: companies } = useCompanies()
  const { data: stages } = useStages()
  const {
    map: resumeMap,
    isLoading: resumesLoading,
    error: resumesError,
  } = useResumeMap()
  const stageOptions =
    stages.length > 0
      ? stages.map((stage) => stage.name)
      : [...DEFAULT_STAGE_OPTIONS]

  const resumesSorted = useMemo(
    () => Object.values(resumeMap).sort((a, b) => a.name.localeCompare(b.name)),
    [resumeMap]
  )

  const {
    register,
    handleSubmit,
    reset,
    setValue,
    watch,
    formState: { isSubmitting },
  } = useForm<FormValues>()

  // Company combobox state — managed separately from react-hook-form
  const [companyInput, setCompanyInput] = useState("")
  const [selectedCompanyId, setSelectedCompanyId] = useState<number | null>(
    null
  )
  const [companySuggestOpen, setCompanySuggestOpen] = useState(false)
  const platformRef = useRef<HTMLButtonElement>(null)
  const detailsRef = useRef<HTMLDetailsElement>(null)
  const companyInputRef = useRef<HTMLInputElement>(null)

  const filteredCompanies = companies.filter((c: CompanyResponse) =>
    c.name.toLowerCase().includes(companyInput.toLowerCase())
  )

  useEffect(() => {
    if (open) {
      if (selectedApplication) {
        reset({
          platform_id: String(selectedApplication.platform_id),
          job_title: selectedApplication.job_title,
          salary:
            selectedApplication.salary != null
              ? String(selectedApplication.salary)
              : "",
          salary_currency: selectedApplication.salary_currency
            ? selectedApplication.salary_currency.toUpperCase()
            : "",
          pay_period: selectedApplication.pay_period ?? "",
          seniority: selectedApplication.seniority ?? "",
          contract_type: selectedApplication.contract_type ?? "",
          work_mode: selectedApplication.work_mode ?? "",
          application_url: selectedApplication.application_url ?? "",
          job_description: selectedApplication.job_description ?? "",
          current_stage: selectedApplication.current_stage,
          status: selectedApplication.status,
          applied_at: selectedApplication.applied_at.slice(0, 10),
          resume_id:
            selectedApplication.resume_id != null
              ? String(selectedApplication.resume_id)
              : "",
        })
        setCompanyInput(selectedApplication.company ?? "")
        setSelectedCompanyId(selectedApplication.company_id ?? null)
      } else {
        reset({
          platform_id: "",
          job_title: "",
          salary: "",
          salary_currency: "",
          pay_period: "",
          seniority: "",
          contract_type: "",
          work_mode: "",
          application_url: "",
          job_description: "",
          current_stage: "application",
          status: initialStatus === "saved" ? "saved" : "active",
          applied_at: todayDateValue(),
          resume_id: "",
        })
        setCompanyInput("")
        setSelectedCompanyId(null)
      }
      setCompanySuggestOpen(false)
    }
  }, [open, selectedApplication, reset, initialStatus])

  async function onSubmit(values: FormValues) {
    if (!values.platform_id) {
      platformRef.current?.focus()
      toast.error("Platform is required")
      return
    }
    if (!values.job_title.trim()) {
      toast.error("Job title is required")
      return
    }

    const companyName = companyInput.trim() || null
    const companyId = companyName ? (selectedCompanyId ?? null) : null

    const salaryTrim = values.salary.trim()
    const salaryParsed = salaryTrim === "" ? NaN : parseFloat(salaryTrim)
    const hasSalary = salaryTrim !== "" && Number.isFinite(salaryParsed)

    if (hasSalary) {
      if (!values.salary_currency.trim() || !values.pay_period.trim()) {
        if (detailsRef.current) detailsRef.current.open = true
        toast.error("Currency and pay period are required when salary is set.")
        return
      }
    }

    if (isEdit && selectedApplication) {
      const data: ApplicationUpdateInput = {
        platform_id: parseInt(values.platform_id),
        job_title: values.job_title.trim(),
        company: companyName,
        company_id: companyId,
        salary: hasSalary ? salaryParsed : null,
        ...(hasSalary
          ? {
              salary_currency: values.salary_currency.trim().toUpperCase(),
              pay_period: values.pay_period as PayPeriod,
            }
          : {}),
        seniority: values.seniority.trim() || null,
        contract_type: values.contract_type.trim() || null,
        work_mode: values.work_mode
          ? (values.work_mode as "remote" | "hybrid" | "onsite")
          : null,
        application_url: values.application_url.trim() || null,
        job_description: values.job_description.trim() || null,
        status: values.status,
        applied_at: values.applied_at as unknown as string,
        resume_id: values.resume_id ? parseInt(values.resume_id) : null,
      }
      const result = await updateApplication(selectedApplication.id, data)
      if (result.error) {
        toast.error(result.error)
        return
      }
      toast.success("Application updated")
    } else {
      const data: ApplicationCreateInput = {
        platform_id: parseInt(values.platform_id),
        job_title: values.job_title.trim(),
        company: companyName,
        company_id: companyId,
        ...(hasSalary
          ? {
              salary: salaryParsed,
              salary_currency: values.salary_currency.trim().toUpperCase(),
              pay_period: values.pay_period as PayPeriod,
            }
          : {}),
        seniority: values.seniority.trim() || undefined,
        contract_type: values.contract_type.trim() || undefined,
        work_mode: values.work_mode
          ? (values.work_mode as "remote" | "hybrid" | "onsite")
          : null,
        application_url: values.application_url.trim() || undefined,
        job_description: values.job_description.trim() || undefined,
        current_stage: values.current_stage,
        status: values.status,
        applied_at: values.applied_at as unknown as string,
        resume_id: values.resume_id ? parseInt(values.resume_id) : undefined,
      }
      const result = await createApplication(data)
      if (result.error) {
        toast.error(result.error)
        return
      }
      toast.success(
        values.status === "saved"
          ? "Job saved for later"
          : "Application created"
      )
    }

    onOpenChange(false)
    onSuccess()
  }

  const currentStageValue = watch("current_stage")
  const statusValue = watch("status")
  const workModeValue = watch("work_mode")
  const platformValue = watch("platform_id")
  const resumeIdValue = watch("resume_id")
  const payPeriodValue = watch("pay_period")
  const salaryCurrencyValue = watch("salary_currency")

  const payPeriodSelectValue = payPeriodValue ? payPeriodValue : NO_PAY_PERIOD
  const currencySelectValue = salaryCurrencyValue
    ? salaryCurrencyValue
    : NO_CURRENCY

  const currencyCodesForSelect = useMemo(() => {
    const c = salaryCurrencyValue?.trim().toUpperCase() ?? ""
    const base = [...CURATED_CURRENCY_CODES]
    if (c.length === 3 && /^[A-Z]{3}$/.test(c) && !base.includes(c)) {
      base.push(c)
      base.sort()
    }
    return base
  }, [salaryCurrencyValue])

  const resumeSelectValue =
    resumeIdValue && resumeIdValue !== "" ? resumeIdValue : NO_RESUME_VALUE

  const parsedResumeId = resumeIdValue ? parseInt(resumeIdValue, 10) : NaN
  const orphanResumeId =
    resumeIdValue !== "" &&
    resumeIdValue != null &&
    Number.isFinite(parsedResumeId) &&
    resumeMap[parsedResumeId] === undefined
      ? parsedResumeId
      : null
  const hasOrphanResume = orphanResumeId != null

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="job-form max-h-[min(90vh,880px)] w-full max-w-[min(100vw-2rem,42rem)] gap-4 overflow-y-auto p-6 sm:max-w-2xl lg:max-w-3xl">
        <DialogHeader>
          <DialogTitle>
            {isEdit
              ? "Edit Application"
              : initialStatus === "saved"
                ? "Save job"
                : "New Application"}
          </DialogTitle>
          {statusValue === "saved" && (
            <DialogDescription>
              Saved jobs only count toward your stats after you apply.
            </DialogDescription>
          )}
        </DialogHeader>

        <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="job_title">Job Title *</Label>
              <Input
                id="job_title"
                required
                {...register("job_title")}
                placeholder="e.g. Backend Engineer"
              />
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="company-input">Company</Label>
              <Popover
                open={companySuggestOpen && filteredCompanies.length > 0}
                onOpenChange={setCompanySuggestOpen}
              >
                <PopoverTrigger asChild>
                  <div className="relative w-full min-w-0">
                    <Input
                      id="company-input"
                      ref={companyInputRef}
                      className="w-full min-w-0"
                      value={companyInput}
                      placeholder="Acme Corp"
                      autoComplete="off"
                      onChange={(e) => {
                        const val = e.target.value
                        setCompanyInput(val)
                        if (selectedCompanyId !== null) {
                          const linked = companies.find(
                            (c: CompanyResponse) => c.id === selectedCompanyId
                          )
                          if (linked && val !== linked.name) {
                            setSelectedCompanyId(null)
                          }
                        }
                        setCompanySuggestOpen(val.length > 0)
                      }}
                      onFocus={() => {
                        if (
                          companyInput.length > 0 &&
                          filteredCompanies.length > 0
                        ) {
                          setCompanySuggestOpen(true)
                        }
                      }}
                    />
                  </div>
                </PopoverTrigger>
                <PopoverContent
                  className="w-[var(--radix-popover-trigger-width)] p-0"
                  align="start"
                  onOpenAutoFocus={(e) => e.preventDefault()}
                >
                  <Command shouldFilter={false}>
                    <CommandList>
                      <CommandGroup>
                        {filteredCompanies.map((c: CompanyResponse) => (
                          <CommandItem
                            key={c.id}
                            value={c.name}
                            onSelect={() => {
                              setCompanyInput(c.name)
                              setSelectedCompanyId(c.id)
                              setCompanySuggestOpen(false)
                              companyInputRef.current?.focus()
                            }}
                          >
                            {c.name}
                          </CommandItem>
                        ))}
                      </CommandGroup>
                    </CommandList>
                  </Command>
                </PopoverContent>
              </Popover>
              {selectedCompanyId !== null && (
                <p className="text-xs text-muted-foreground">
                  Linked to company record
                </p>
              )}
            </div>

            <div className="flex flex-col gap-1.5">
              <Label>Platform *</Label>
              <Select
                value={platformValue}
                onValueChange={(v) => setValue("platform_id", v)}
              >
                <SelectTrigger
                  ref={platformRef}
                  aria-label="Platform"
                  className="w-full min-w-0"
                >
                  <SelectValue placeholder="Select platform" />
                </SelectTrigger>
                <SelectContent>
                  {platforms.map((p: JobPlatformResponse) => (
                    <SelectItem key={p.id} value={String(p.id)}>
                      {p.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="application_url">Application URL</Label>
              <Input
                id="application_url"
                type="url"
                {...register("application_url")}
                placeholder="https://…"
              />
            </div>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3 sm:gap-4">
            <div className="flex min-w-0 flex-col gap-1.5">
              <Label>Current Stage {isEdit ? "(read-only)" : "*"}</Label>
              {isEdit ? (
                <div className="flex flex-col gap-1">
                  <Input
                    value={currentStageValue}
                    readOnly
                    className="cursor-not-allowed opacity-60"
                  />
                  <p className="text-xs text-muted-foreground">
                    Change stages in History.
                  </p>
                </div>
              ) : (
                <Select
                  value={currentStageValue}
                  onValueChange={(v) => setValue("current_stage", v)}
                >
                  <SelectTrigger
                    aria-label="Current stage"
                    className="w-full min-w-0"
                  >
                    <SelectValue placeholder="Select stage" />
                  </SelectTrigger>
                  <SelectContent>
                    {stageOptions.map((s) => (
                      <SelectItem key={s} value={s}>
                        {s}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            </div>

            <div className="flex min-w-0 flex-col gap-1.5">
              <Label>Status *</Label>
              <Select
                value={statusValue}
                onValueChange={(v) => setValue("status", v)}
              >
                <SelectTrigger aria-label="Status" className="w-full min-w-0">
                  <SelectValue placeholder="Select status" />
                </SelectTrigger>
                <SelectContent>
                  {STATUS_OPTIONS.map((s) => (
                    <SelectItem key={s} value={s}>
                      {STATUS_LABELS[s]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="applied_at">
                {statusValue === "saved" ? "Saved on *" : "Date Applied *"}
              </Label>
              <Input
                id="applied_at"
                required
                type="date"
                {...register("applied_at")}
              />
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label>Resume</Label>
            {resumesLoading ? (
              <p className="text-sm text-muted-foreground">Loading resumes…</p>
            ) : resumesError ? (
              <p className="text-sm text-destructive">{resumesError}</p>
            ) : (
              <Select
                value={
                  hasOrphanResume ? String(orphanResumeId) : resumeSelectValue
                }
                onValueChange={(v) =>
                  setValue("resume_id", v === NO_RESUME_VALUE ? "" : v)
                }
              >
                <SelectTrigger aria-label="Resume" className="w-full min-w-0">
                  <SelectValue placeholder="No resume" />
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    <SelectItem value={NO_RESUME_VALUE}>No resume</SelectItem>
                    {hasOrphanResume ? (
                      <SelectItem value={String(orphanResumeId)}>
                        Resume #{orphanResumeId} (removed or unavailable)
                      </SelectItem>
                    ) : null}
                    {resumesSorted.map((r) => (
                      <SelectItem key={r.id} value={String(r.id)}>
                        {r.name}
                        {r.archived_at ? " (archived)" : ""}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
            )}
          </div>
          <details ref={detailsRef} className="job-options" open={isEdit}>
            <summary>Role details & compensation</summary>
            <div className="space-y-4">
              <FieldGroup className="gap-4">
                <div>
                  <FieldTitle className="text-sm">Compensation</FieldTitle>
                  <FieldDescription>
                    Optional. If you enter an amount, choose currency and pay
                    period.
                  </FieldDescription>
                </div>
                <div className="grid w-full min-w-0 grid-cols-1 gap-4 md:grid-cols-3">
                  <Field>
                    <FieldLabel htmlFor="salary">Salary</FieldLabel>
                    <Input
                      id="salary"
                      type="number"
                      step="0.01"
                      className="w-full min-w-0"
                      {...register("salary")}
                      placeholder="0.00"
                    />
                  </Field>
                  <Field>
                    <FieldLabel>Currency</FieldLabel>
                    <Select
                      value={currencySelectValue}
                      onValueChange={(v) =>
                        setValue("salary_currency", v === NO_CURRENCY ? "" : v)
                      }
                    >
                      <SelectTrigger
                        aria-label="Currency"
                        className="w-full min-w-0"
                      >
                        <SelectValue placeholder="Select" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectGroup>
                          <SelectItem value={NO_CURRENCY}>—</SelectItem>
                          {currencyCodesForSelect.map((code) => (
                            <SelectItem key={code} value={code}>
                              {code}
                            </SelectItem>
                          ))}
                        </SelectGroup>
                      </SelectContent>
                    </Select>
                  </Field>
                  <Field>
                    <FieldLabel>Pay period</FieldLabel>
                    <Select
                      value={payPeriodSelectValue}
                      onValueChange={(v) =>
                        setValue("pay_period", v === NO_PAY_PERIOD ? "" : v)
                      }
                    >
                      <SelectTrigger
                        aria-label="Pay period"
                        className="w-full min-w-0"
                      >
                        <SelectValue placeholder="Select" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectGroup>
                          <SelectItem value={NO_PAY_PERIOD}>—</SelectItem>
                          {PAY_PERIODS.map((p) => (
                            <SelectItem key={p.value} value={p.value}>
                              {p.label}
                            </SelectItem>
                          ))}
                        </SelectGroup>
                      </SelectContent>
                    </Select>
                  </Field>
                </div>
              </FieldGroup>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3 sm:gap-4">
                <div className="flex min-w-0 flex-col gap-1.5">
                  <Label htmlFor="seniority">Seniority</Label>
                  <Input
                    id="seniority"
                    {...register("seniority")}
                    placeholder="e.g. Senior"
                  />
                </div>
                <div className="flex min-w-0 flex-col gap-1.5">
                  <Label>Work mode</Label>
                  <Select
                    value={workModeValue ? workModeValue : NO_WORK_MODE}
                    onValueChange={(v) =>
                      setValue("work_mode", v === NO_WORK_MODE ? "" : v)
                    }
                  >
                    <SelectTrigger
                      aria-label="Work mode"
                      className="w-full min-w-0"
                    >
                      <SelectValue placeholder="Not set" />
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
                <div className="flex min-w-0 flex-col gap-1.5">
                  <Label htmlFor="contract_type">Regime / contract type</Label>
                  <Input
                    id="contract_type"
                    list="contract-type-suggestions"
                    {...register("contract_type")}
                    placeholder="e.g. CLT, PJ, Full-time"
                  />
                  <datalist id="contract-type-suggestions">
                    {CONTRACT_SUGGESTIONS.map((option) => (
                      <option key={option} value={option} />
                    ))}
                  </datalist>
                </div>
              </div>
            </div>
          </details>
          <details
            className="job-options"
            open={!!selectedApplication?.job_description}
          >
            <summary>Job description</summary>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="job_description">Job description</Label>
              <Textarea
                id="job_description"
                {...register("job_description")}
                className="min-h-32"
              />
            </div>
          </details>
          <div className="job-footer">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
            >
              Cancel
            </Button>
            <Button disabled={isSubmitting} type="submit">
              {isEdit
                ? "Save Changes"
                : statusValue === "saved"
                  ? "Save Job"
                  : "Create Application"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
