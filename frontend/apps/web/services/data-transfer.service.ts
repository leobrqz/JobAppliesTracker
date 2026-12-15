import { apiRequest, type ApiResult } from "./api-client"
import { getApiBase } from "./api-base"

const BASE_URL = getApiBase()

export function applicationsCsvUrl(archived = false): string {
  return `${BASE_URL}/api/data/export.csv${archived ? "?archived=true" : ""}`
}

export function backupUrl(): string {
  return `${BASE_URL}/api/data/backup`
}

export interface RestoreResult {
  restored: boolean
  safety_backup: string
  counts: {
    applications: number
    resumes: number
    history_entries: number
  }
}

export function restoreBackup(file: File): Promise<ApiResult<RestoreResult>> {
  const body = new FormData()
  body.append("backup", file)
  return apiRequest<RestoreResult>("/api/data/restore", { method: "POST", body })
}
