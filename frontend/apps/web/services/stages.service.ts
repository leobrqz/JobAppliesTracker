import { apiRequest, type ApiResult } from "./api-client"
import type { StageResponse } from "@/types"

export function getStages(): Promise<ApiResult<StageResponse[]>> {
  return apiRequest<StageResponse[]>("/api/meta/stages")
}

export function createStage(name: string): Promise<ApiResult<StageResponse>> {
  return apiRequest<StageResponse>("/api/meta/stages", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  })
}

export function updateStage(
  id: number,
  data: { name?: string; position?: number },
): Promise<ApiResult<StageResponse>> {
  return apiRequest<StageResponse>(`/api/meta/stages/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  })
}

export function reorderStages(ids: number[]): Promise<ApiResult<StageResponse[]>> {
  return apiRequest<StageResponse[]>("/api/meta/stages/order", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ids }),
  })
}

export function deleteStage(id: number): Promise<ApiResult<null>> {
  return apiRequest<null>(`/api/meta/stages/${id}`, { method: "DELETE" })
}
