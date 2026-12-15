import { apiRequest, type ApiResult } from "./api-client"
import type {
  ApplicationCreateInput,
  ApplicationFilters,
  ApplicationHistoryCreate,
  ApplicationHistoryResponse,
  ApplicationHistoryUpdate,
  ApplicationResponse,
  ApplicationUpdateInput,
} from "@/types"

function buildFiltersQuery(filters?: ApplicationFilters): string {
  const params = new URLSearchParams()
  if (filters?.status) params.set("status", filters.status)
  if (filters?.stage) params.set("stage", filters.stage)
  if (filters?.platform_id !== undefined) params.set("platform_id", String(filters.platform_id))
  if (filters?.company_id !== undefined) params.set("company_id", String(filters.company_id))
  if (filters?.work_mode) params.set("work_mode", filters.work_mode)
  if (filters?.q) params.set("q", filters.q)
  if (filters?.archived !== undefined) params.set("archived", String(filters.archived))
  const qs = params.toString()
  return qs ? `?${qs}` : ""
}

export function getApplications(filters?: ApplicationFilters): Promise<ApiResult<ApplicationResponse[]>> {
  return apiRequest<ApplicationResponse[]>(`/api/applications/${buildFiltersQuery(filters)}`)
}

export function getApplicationSummaries(filters?: ApplicationFilters): Promise<ApiResult<ApplicationResponse[]>> {
  return apiRequest<ApplicationResponse[]>(`/api/applications/summary${buildFiltersQuery(filters)}`)
}

export function getApplication(id: number): Promise<ApiResult<ApplicationResponse>> {
  return apiRequest<ApplicationResponse>(`/api/applications/${id}`)
}

export function getApplicationLabels(ids?: number[]): Promise<ApiResult<Array<{ id: number; job_title: string; company?: string | null }>>> {
  const qs = ids && ids.length ? `?ids=${ids.join(",")}` : ""
  return apiRequest<Array<{ id: number; job_title: string; company?: string | null }>>(`/api/applications/labels${qs}`)
}

export function createApplication(data: ApplicationCreateInput): Promise<ApiResult<ApplicationResponse>> {
  return apiRequest<ApplicationResponse>("/api/applications/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function updateApplication(id: number, data: ApplicationUpdateInput): Promise<ApiResult<ApplicationResponse>> {
  return apiRequest<ApplicationResponse>(`/api/applications/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function deleteApplication(id: number): Promise<ApiResult<null>> {
  return apiRequest<null>(`/api/applications/${id}`, { method: "DELETE" })
}

export function archiveApplication(id: number): Promise<ApiResult<ApplicationResponse>> {
  return apiRequest<ApplicationResponse>(`/api/applications/${id}/archive`, { method: "POST" })
}

export function restoreApplication(id: number): Promise<ApiResult<ApplicationResponse>> {
  return apiRequest<ApplicationResponse>(`/api/applications/${id}/restore`, { method: "POST" })
}

export function getApplicationHistory(applicationId: number): Promise<ApiResult<ApplicationHistoryResponse[]>> {
  return apiRequest<ApplicationHistoryResponse[]>(`/api/applications/${applicationId}/history`)
}

export function advanceStage(
  applicationId: number,
  data: ApplicationHistoryCreate,
): Promise<ApiResult<ApplicationHistoryResponse>> {
  return apiRequest<ApplicationHistoryResponse>(`/api/applications/${applicationId}/history`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function deleteHistoryEntry(applicationId: number, historyId: number): Promise<ApiResult<null>> {
  return apiRequest<null>(`/api/applications/${applicationId}/history/${historyId}`, { method: "DELETE" })
}

export function updateHistoryEntry(
  applicationId: number,
  historyId: number,
  data: ApplicationHistoryUpdate,
): Promise<ApiResult<ApplicationHistoryResponse>> {
  return apiRequest<ApplicationHistoryResponse>(`/api/applications/${applicationId}/history/${historyId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}
