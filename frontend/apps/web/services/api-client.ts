import { getApiBase } from "./api-base"

const BASE_URL = getApiBase()

export type ApiResult<T> = { data: T; error: null } | { data: null; error: string }

// Short-lived GET coalescing: several components mount together and request the
// same lists (platforms, companies, stages, resumes...). Sharing the in-flight
// request and keeping successful GETs for a brief window removes duplicate
// traffic without serving stale data after any mutation (which clears the cache
// immediately) or after the browser regains focus.
const GET_CACHE_TTL_MS = 1000
const MAX_CACHE_ENTRIES = 128
type CachedResult = Promise<ApiResult<unknown>>
const getCache = new Map<string, { expires: number; result: CachedResult }>()
let cacheGeneration = 0

export function invalidateApiCache(): void {
  cacheGeneration += 1
  getCache.clear()
}

if (typeof window !== "undefined") {
  window.addEventListener("focus", () => invalidateApiCache())
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") invalidateApiCache()
  })
}

function normalizeErrorMessage(status: number, body: unknown): string {
  if (body && typeof body === "object") {
    const anyBody = body as any
    if (typeof anyBody.detail === "string") {
      const ref = anyBody.ref
      if (typeof ref === "string" && ref.length > 0) {
        return `${anyBody.detail} Reference: ${ref}`
      }
      return anyBody.detail
    }
    if (Array.isArray(anyBody.detail)) {
      const messages = anyBody.detail
        .map((item: unknown) => {
          if (item && typeof item === "object" && typeof (item as any).msg === "string") {
            return (item as any).msg
          }
          return ""
        })
        .filter(Boolean)
      if (messages.length > 0) {
        return messages.join("; ")
      }
    }
    if (typeof anyBody.message === "string") {
      return anyBody.message
    }
    if (typeof anyBody.error === "string") {
      return anyBody.error
    }
  }
  return `Error ${status}`
}

async function performRequest<T>(path: string, options?: RequestInit): Promise<ApiResult<T>> {
  try {
    const response = await fetch(`${BASE_URL}${path}`, options)

    if (response.status === 204) {
      return { data: null as T, error: null }
    }

    if (!response.ok) {
      try {
        const body = await response.json()
        const message = normalizeErrorMessage(response.status, body)
        return { data: null, error: message }
      } catch {
        return { data: null, error: `Error ${response.status}` }
      }
    }

    const data = await response.json()
    return { data, error: null }
  } catch {
    return { data: null, error: "Network error" }
  }
}

export async function apiRequest<T>(
  path: string,
  options?: RequestInit,
): Promise<ApiResult<T>> {
  const method = (options?.method ?? "GET").toUpperCase()
  const cacheable = method === "GET" && !options?.signal && typeof window !== "undefined"
  if (!cacheable) {
    // Any write invalidates both cached and in-flight GET results.
    invalidateApiCache()
    return performRequest<T>(path, options)
  }

  const now = Date.now()
  const cached = getCache.get(path)
  if (cached && cached.expires > now) {
    return cached.result as Promise<ApiResult<T>>
  }

  const generation = cacheGeneration
  const result = performRequest<T>(path, options)
  if (getCache.size >= MAX_CACHE_ENTRIES) {
    const oldest = getCache.keys().next().value
    if (oldest !== undefined) getCache.delete(oldest)
  }
  getCache.set(path, { expires: now + GET_CACHE_TTL_MS, result: result as CachedResult })
  void result.then((settled) => {
    if (settled.error !== null && cacheGeneration === generation) {
      const entry = getCache.get(path)
      if (entry && entry.result === (result as CachedResult)) getCache.delete(path)
    }
  })
  return result
}
