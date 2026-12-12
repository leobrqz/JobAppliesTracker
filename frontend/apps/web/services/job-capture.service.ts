import { apiRequest, type ApiResult } from "./api-client"
import type { DuplicateMatch, JobCapturePreview, JobCaptureRequest } from "@/types"

export function previewJobUrl(data: JobCaptureRequest): Promise<ApiResult<JobCapturePreview>> {
  return apiRequest<JobCapturePreview>("/api/job-capture/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function checkJobDuplicates(params: {
  url?: string
  company?: string
  job_title?: string
  exclude_application_id?: number
}): Promise<ApiResult<DuplicateMatch[]>> {
  const query = new URLSearchParams()
  if (params.url) query.set("url", params.url)
  if (params.company) query.set("company", params.company)
  if (params.job_title) query.set("job_title", params.job_title)
  if (params.exclude_application_id !== undefined) {
    query.set("exclude_application_id", String(params.exclude_application_id))
  }
  return apiRequest<DuplicateMatch[]>(`/api/job-capture/duplicates?${query.toString()}`)
}
