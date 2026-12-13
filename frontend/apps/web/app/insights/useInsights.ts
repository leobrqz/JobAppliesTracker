"use client"

import { useEffect, useState } from "react"
import { getJobMatch, getJobRanking, getOverview } from "./api"
import type {
  MatchReport,
  OverviewFilters,
  OverviewResponse,
  RankingResponse,
} from "./types"

interface QueryState<T> {
  data: T | null
  isLoading: boolean
  error: string | null
  refetch: () => void
}

interface Snapshot<T> {
  key: string
  data: T | null
  error: string | null
  loading: boolean
}

export function useOverview(filters: OverviewFilters): QueryState<OverviewResponse> {
  const [version, setVersion] = useState(0)
  const filterKey = JSON.stringify(filters)
  const requestKey = `${filterKey}:${version}`
  const [snapshot, setSnapshot] = useState<Snapshot<OverviewResponse>>({
    key: "",
    data: null,
    error: null,
    loading: true,
  })

  useEffect(() => {
    let cancelled = false
    const parsed = JSON.parse(filterKey) as OverviewFilters
    getOverview(parsed).then((result) => {
      if (cancelled) return
      setSnapshot({
        key: requestKey,
        data: result.data ?? null,
        error: result.error,
        loading: false,
      })
    })
    return () => { cancelled = true }
  }, [filterKey, requestKey])

  const current = snapshot.key === requestKey
  return {
    data: current ? snapshot.data : null,
    isLoading: !current || snapshot.loading,
    error: current ? snapshot.error : null,
    refetch: () => setVersion((value) => value + 1),
  }
}

export function useRanking(resumeId: number | null): QueryState<RankingResponse> {
  const [version, setVersion] = useState(0)
  const requestKey = `${resumeId ?? "profile"}:${version}`
  const [snapshot, setSnapshot] = useState<Snapshot<RankingResponse>>({
    key: "",
    data: null,
    error: null,
    loading: true,
  })

  useEffect(() => {
    let cancelled = false
    getJobRanking(resumeId).then((result) => {
      if (cancelled) return
      setSnapshot({
        key: requestKey,
        data: result.data ?? null,
        error: result.error,
        loading: false,
      })
    })
    return () => { cancelled = true }
  }, [resumeId, requestKey])

  const current = snapshot.key === requestKey
  return {
    data: current ? snapshot.data : null,
    isLoading: !current || snapshot.loading,
    error: current ? snapshot.error : null,
    refetch: () => setVersion((value) => value + 1),
  }
}

export interface MatchQueryState {
  data: MatchReport | null
  isLoading: boolean
  error: string | null
}

export function useJobMatch(
  jobId: number | null,
  resumeId: number | null
): MatchQueryState {
  const requestKey = `${jobId ?? "none"}:${resumeId ?? "profile"}`
  const [snapshot, setSnapshot] = useState<Snapshot<MatchReport>>({
    key: "",
    data: null,
    error: null,
    loading: false,
  })

  useEffect(() => {
    if (jobId === null) return
    let cancelled = false
    getJobMatch(jobId, resumeId).then((result) => {
      if (cancelled) return
      setSnapshot({
        key: requestKey,
        data: result.data ?? null,
        error: result.error,
        loading: false,
      })
    })
    return () => { cancelled = true }
  }, [jobId, resumeId, requestKey])

  const current = snapshot.key === requestKey
  return {
    data: jobId !== null && current ? snapshot.data : null,
    isLoading: jobId !== null && (!current || snapshot.loading),
    error: jobId !== null && current ? snapshot.error : null,
  }
}
