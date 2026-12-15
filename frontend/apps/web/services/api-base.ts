declare global {
  interface Window {
    __JOBTRACKER_CONFIG__?: { apiUrl?: string; routeChunks?: Record<string, string[]> }
  }
}

/**
 * Base URL of the backend API.
 *
 * The portable launcher serves `/runtime-config` so each launch can point the
 * same build at the loopback port it selected. Development and tests keep
 * using NEXT_PUBLIC_API_URL (or the historical localhost:8000 default).
 */
export function getApiBase(): string {
  if (typeof window !== "undefined") {
    const runtime = window.__JOBTRACKER_CONFIG__?.apiUrl?.trim()
    if (runtime) return runtime.replace(/\/$/, "")
  }
  return (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "")
}
