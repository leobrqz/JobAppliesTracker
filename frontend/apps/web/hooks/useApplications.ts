"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { getApplicationSummaries } from "@/services/applications.service"
import type { ApplicationFilters, ApplicationResponse } from "@/types"

export function useApplications(filters: ApplicationFilters = {}) {
  const [data, setData] = useState<ApplicationResponse[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const requestId = useRef(0)

  const fetchData = useCallback(async () => {
    // Typing in the search box fires one request per keystroke; ignore any
    // response that is older than the latest request so the table never shows
    // results for a previous query.
    const currentRequest = ++requestId.current
    setIsLoading(true)
    setError(null)
    const result = await getApplicationSummaries(filters)
    if (currentRequest !== requestId.current) return
    if (result.error !== null) {
      setError(result.error)
    } else {
      setData(result.data)
    }
    setIsLoading(false)
  }, [JSON.stringify(filters)]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    fetchData()
  }, [fetchData])

  return { data, isLoading, error, refetch: fetchData, setData }
}
