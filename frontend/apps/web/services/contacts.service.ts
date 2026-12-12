import { apiRequest, type ApiResult } from "./api-client"
import type { ContactCreate, ContactResponse, ContactUpdate } from "@/types"

export interface ContactParams {
  application_id?: number
  q?: string
  limit?: number
}

function buildQuery(params?: ContactParams): string {
  if (!params) return ""
  const qs = new URLSearchParams()
  if (params.application_id !== undefined) qs.set("application_id", String(params.application_id))
  if (params.q) qs.set("q", params.q)
  if (params.limit !== undefined) qs.set("limit", String(params.limit))
  const query = qs.toString()
  return query ? `?${query}` : ""
}

export function getContacts(params?: ContactParams): Promise<ApiResult<ContactResponse[]>> {
  return apiRequest<ContactResponse[]>(`/api/contacts/${buildQuery(params)}`)
}

export function createContact(data: ContactCreate): Promise<ApiResult<ContactResponse>> {
  return apiRequest<ContactResponse>("/api/contacts/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function updateContact(id: number, data: ContactUpdate): Promise<ApiResult<ContactResponse>> {
  return apiRequest<ContactResponse>(`/api/contacts/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function deleteContact(id: number): Promise<ApiResult<null>> {
  return apiRequest<null>(`/api/contacts/${id}`, { method: "DELETE" })
}
