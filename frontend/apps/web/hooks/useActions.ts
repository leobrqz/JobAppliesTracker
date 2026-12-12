"use client"

import { useCallback, useEffect, useState } from "react"
import { getActions, type ActionParams } from "@/services/actions.service"
import type { ActionResponse } from "@/types"

export function useActions(params?: ActionParams) {
  const [data, setData] = useState<ActionResponse[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchData = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    const result = await getActions(params)
    if (result.error !== null) {
      setError(result.error)
    } else {
      setData(result.data)
    }
    setIsLoading(false)
  }, [JSON.stringify(params)]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    fetchData()
  }, [fetchData])

  return { data, isLoading, error, refetch: fetchData, setData }
}
