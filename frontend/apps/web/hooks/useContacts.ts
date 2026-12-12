"use client"

import { useCallback, useEffect, useState } from "react"
import { getContacts, type ContactParams } from "@/services/contacts.service"
import type { ContactResponse } from "@/types"

export function useContacts(params?: ContactParams) {
  const [data, setData] = useState<ContactResponse[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchData = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    const result = await getContacts(params)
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
