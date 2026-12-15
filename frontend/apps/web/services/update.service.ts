import { apiRequest, type ApiResult } from "./api-client"

export type UpdateStatusValue =
  | "idle"
  | "checking"
  | "up_to_date"
  | "available"
  | "downloading"
  | "verifying"
  | "restarting"
  | "error"

export interface UpdateStatus {
  status: UpdateStatusValue
  message: string
  error: string | null
  current_version: string
  latest_version: string | null
  update_available: boolean
  release_url: string
  releases_url: string
  manual_update_url: string
  tag: string | null
  asset: string | null
  sha256: string | null
  size: number | null
  published_at: string | null
  progress: number
  last_checked: string | null
  checking: boolean
  installing: boolean
  portable: boolean
  platform: string
}

export function getUpdateStatus(): Promise<ApiResult<UpdateStatus>> {
  return apiRequest<UpdateStatus>("/api/update/status")
}

export function checkForUpdate(): Promise<ApiResult<UpdateStatus>> {
  return apiRequest<UpdateStatus>("/api/update/check", { method: "POST" })
}

export function installUpdate(): Promise<ApiResult<UpdateStatus>> {
  return apiRequest<UpdateStatus>("/api/update/install", { method: "POST" })
}
