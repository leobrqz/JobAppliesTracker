import { apiRequest, type ApiResult } from "./api-client"
import type {
  ActionCreate,
  ActionPriority,
  ActionResponse,
  ActionStatus,
  ActionUpdate,
  ChecklistItemResponse,
} from "@/types"

export interface ActionParams {
  application_id?: number
  status?: ActionStatus
  priority?: ActionPriority
  overdue?: boolean
  due_before?: string
  due_after?: string
  q?: string
  limit?: number
}

function buildQuery(params?: ActionParams): string {
  if (!params) return ""
  const qs = new URLSearchParams()
  if (params.application_id !== undefined) qs.set("application_id", String(params.application_id))
  if (params.status) qs.set("status", params.status)
  if (params.priority) qs.set("priority", params.priority)
  if (params.overdue) qs.set("overdue", "true")
  if (params.due_before) qs.set("due_before", params.due_before)
  if (params.due_after) qs.set("due_after", params.due_after)
  if (params.q) qs.set("q", params.q)
  if (params.limit !== undefined) qs.set("limit", String(params.limit))
  const query = qs.toString()
  return query ? `?${query}` : ""
}

export function getActions(params?: ActionParams): Promise<ApiResult<ActionResponse[]>> {
  return apiRequest<ActionResponse[]>(`/api/actions/${buildQuery(params)}`)
}

export function getReminderActions(): Promise<ApiResult<ActionResponse[]>> {
  return apiRequest<ActionResponse[]>("/api/actions/reminders")
}

export function getAction(id: number): Promise<ApiResult<ActionResponse>> {
  return apiRequest<ActionResponse>(`/api/actions/${id}`)
}

export function createAction(data: ActionCreate): Promise<ApiResult<ActionResponse>> {
  return apiRequest<ActionResponse>("/api/actions/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function updateAction(id: number, data: ActionUpdate): Promise<ApiResult<ActionResponse>> {
  return apiRequest<ActionResponse>(`/api/actions/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function deleteAction(id: number): Promise<ApiResult<null>> {
  return apiRequest<null>(`/api/actions/${id}`, { method: "DELETE" })
}

export function addChecklistItem(
  actionId: number,
  data: { label: string; done?: boolean; position?: number },
): Promise<ApiResult<ChecklistItemResponse>> {
  return apiRequest<ChecklistItemResponse>(`/api/actions/${actionId}/checklist`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function updateChecklistItem(
  actionId: number,
  itemId: number,
  data: { label?: string; done?: boolean; position?: number },
): Promise<ApiResult<ChecklistItemResponse>> {
  return apiRequest<ChecklistItemResponse>(`/api/actions/${actionId}/checklist/${itemId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function deleteChecklistItem(actionId: number, itemId: number): Promise<ApiResult<null>> {
  return apiRequest<null>(`/api/actions/${actionId}/checklist/${itemId}`, { method: "DELETE" })
}
