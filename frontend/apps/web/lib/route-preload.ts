"use client"

/**
 * Point-in-time JS chunk prefetching for the static portable export.
 *
 * Next's static export prefetches RSC payloads for visible links but loads a
 * route's JS chunks only when the route is opened. The build writes the
 * route -> chunk map into /runtime-config (no extra request); this helper warms
 * only the chunks of a route, either once when the page is idle (Applications)
 * or when the user shows intent (hover/focus/touch on a sidebar link).
 * It never polls, never fetches data, and skips routes in the current document
 * or already handled in this tab session.
 */

const SESSION_KEY = "jat.route-preload.v1"
const requested = new Set<string>()
const handledRoutes = new Set<string>()

function loadSessionRoutes(): Set<string> {
  try {
    const raw = window.sessionStorage.getItem(SESSION_KEY)
    if (!raw) return new Set()
    const parsed: unknown = JSON.parse(raw)
    return new Set(Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === "string") : [])
  } catch {
    return new Set()
  }
}

let sessionRoutes: Set<string> | null = null

function saveSessionRoute(route: string): void {
  if (!sessionRoutes) sessionRoutes = loadSessionRoutes()
  sessionRoutes.add(route)
  try {
    window.sessionStorage.setItem(SESSION_KEY, JSON.stringify([...sessionRoutes]))
  } catch {
    // Storage may be unavailable; the in-memory guard still prevents repeats.
  }
}

function wasHandled(route: string): boolean {
  if (handledRoutes.has(route)) return true
  if (!sessionRoutes) sessionRoutes = loadSessionRoutes()
  return sessionRoutes.has(route)
}

function chunkAlreadyInDocument(href: string): boolean {
  try {
    const path = new URL(href, window.location.href).pathname
    return Boolean(document.querySelector(`script[src="${CSS.escape(path)}"]`))
  } catch {
    return false
  }
}

export function preloadRoute(input: string): void {
  if (typeof window === "undefined" || typeof document === "undefined") return
  const route = input.split("#")[0]?.split("?")[0] ?? ""
  if (!route || route === window.location.pathname) return
  const chunks = window.__JOBTRACKER_CONFIG__?.routeChunks?.[route]
  if (!chunks || chunks.length === 0) return
  if (wasHandled(route)) return
  handledRoutes.add(route)
  saveSessionRoute(route)
  for (const href of chunks) {
    if (requested.has(href)) continue
    if (chunkAlreadyInDocument(href)) {
      requested.add(href)
      continue
    }
    if (document.querySelector(`link[data-jt-preload="${CSS.escape(href)}"]`)) {
      requested.add(href)
      continue
    }
    const link = document.createElement("link")
    link.rel = "prefetch"
    link.as = "script"
    // Chromium honours low fetch priority for this hint; it stays out of the
    // critical path and reuses the normal HTTP cache on later navigation.
    link.setAttribute("fetchpriority", "low")
    link.href = href
    link.setAttribute("data-jt-preload", href)
    document.head.appendChild(link)
    requested.add(href)
  }
}
