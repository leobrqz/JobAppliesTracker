import { apiRequest, type ApiResult } from "@/services/api-client"
import type {
  MatchReport,
  OverviewFilters,
  OverviewResponse,
  RankingResponse,
} from "./types"

function queryString(values: object): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) {
    if (value === undefined || value === null || value === "") continue
    params.set(key, String(value))
  }
  const query = params.toString()
  return query ? `?${query}` : ""
}

export function getOverview(
  filters: OverviewFilters
): Promise<ApiResult<OverviewResponse>> {
  return apiRequest<OverviewResponse>(
    `/api/insights/overview${queryString(filters)}`
  )
}

export function getJobRanking(
  resumeId?: number | null
): Promise<ApiResult<RankingResponse>> {
  return apiRequest<RankingResponse>(
    `/api/insights/jobs/ranking${queryString({
      resume_id: resumeId,
      limit: 100,
    })}`
  )
}

export function getJobMatch(
  jobId: number,
  resumeId?: number | null
): Promise<ApiResult<MatchReport>> {
  return apiRequest<MatchReport>(
    `/api/insights/jobs/${jobId}/match${queryString({
      resume_id: resumeId,
    })}`
  )
}
