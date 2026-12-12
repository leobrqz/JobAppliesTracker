"use client"

import { useCallback, useEffect, useState } from "react"
import { getApplicationDocuments } from "@/services/application-documents.service"
import type { ApplicationDocumentResponse } from "@/types"

export function useApplicationDocuments(applicationId: number | null, enabled = true) {
  const [data, setData] = useState<ApplicationDocumentResponse[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const fetchData = useCallback(async () => {
    if (applicationId == null || !enabled) {
      setData([])
      return
    }
    setIsLoading(true)
    setError(null)
    const result = await getApplicationDocuments(applicationId)
    if (result.error !== null) {
      setError(result.error)
    } else {
      setData(result.data)
    }
    setIsLoading(false)
  }, [applicationId, enabled])

  useEffect(() => {
    fetchData()
  }, [fetchData])

  return { data, isLoading, error, refetch: fetchData, setData }
}
