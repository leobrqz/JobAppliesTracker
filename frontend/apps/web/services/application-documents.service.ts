import { apiRequest, type ApiResult } from "./api-client"
import type { ApplicationDocumentResponse, DocumentType } from "@/types"

const BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"

export function getApplicationDocuments(
  applicationId: number,
): Promise<ApiResult<ApplicationDocumentResponse[]>> {
  return apiRequest<ApplicationDocumentResponse[]>(`/api/applications/${applicationId}/documents`)
}

export function uploadApplicationDocument(
  applicationId: number,
  data: {
    file: File
    name?: string
    document_type: DocumentType
    description?: string
  },
): Promise<ApiResult<ApplicationDocumentResponse>> {
  const form = new FormData()
  form.set("file", data.file)
  if (data.name) form.set("name", data.name)
  form.set("document_type", data.document_type)
  if (data.description) form.set("description", data.description)
  return apiRequest<ApplicationDocumentResponse>(`/api/applications/${applicationId}/documents`, {
    method: "POST",
    body: form,
  })
}

export function updateApplicationDocument(
  documentId: number,
  data: { name?: string; document_type?: DocumentType; description?: string },
): Promise<ApiResult<ApplicationDocumentResponse>> {
  return apiRequest<ApplicationDocumentResponse>(`/api/documents/${documentId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function deleteApplicationDocument(documentId: number): Promise<ApiResult<null>> {
  return apiRequest<null>(`/api/documents/${documentId}`, { method: "DELETE" })
}

export function getApplicationDocumentDownloadUrl(documentId: number): string {
  return `${BASE_URL}/api/documents/${documentId}/download`
}
