import { apiRequest } from "./api-client"

export const memoryKinds = {
  professional: "Professional",
  preferences: "Preferences",
  historical: "Historical",
  achievement: "Achievement",
  project: "Project",
  background: "Background",
  preference: "Preference",
  writing: "Writing style",
} as const

export const memoryScopes = {
  resume: "Chat & resumes",
  chat: "Chat only",
  private: "Private",
} as const

export type MemoryKind = keyof typeof memoryKinds
export type MemoryScope = keyof typeof memoryScopes

export type MemoryDraft = {
  text: string
  kind: MemoryKind
  scope: MemoryScope
}

export type MemoryNote = MemoryDraft & {
  id: number
  source: string
  version: number
  updated_at: string | null
  indexed: boolean
}

export type MemoryRef = MemoryDraft & {
  id: number
  version: number
}

export type MemoryStatus = {
  configured: boolean
  semantic: boolean
  indexed: number
  model: string
}

export type MemorySuggestion = MemoryDraft & {
  id: number
  origin: string
  origin_type: "experience" | "project" | "application" | "chat" | string
  status: "pending" | "accepted" | "dismissed" | string
}

export type DuplicateGroup = { notes: MemoryRef[] }
export type MemoryConflict = { notes: MemoryRef[]; reason: string }
export type SearchResult = { semantic: boolean; items: MemoryNote[] }

const base = "/api/memory"

function request<T>(path: string, options?: RequestInit) {
  return apiRequest<T>(base + path, { cache: "no-store", ...options })
}

function send<T>(path: string, method: "POST" | "PUT", body: object) {
  return request<T>(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export const memory = {
  status(signal?: AbortSignal) {
    return request<MemoryStatus>("/status", { signal })
  },
  notes(query = "", signal?: AbortSignal) {
    const q = query.trim()
    return request<MemoryNote[]>(
      "/notes" + (q ? "?" + new URLSearchParams({ q }) : ""),
      { signal }
    )
  },
  create(note: MemoryDraft) {
    return send<MemoryNote>("/notes", "POST", { ...note, source: "manual" })
  },
  update(note: MemoryDraft, row: MemoryRef) {
    return send<MemoryNote>(
      "/notes/" + row.id + "?version=" + row.version,
      "PUT",
      note
    )
  },
  remove(row: MemoryRef) {
    return request<{ deleted: number }>(
      "/notes/" + row.id + "?version=" + row.version,
      { method: "DELETE" }
    )
  },
  indexNote(id: number) {
    return request<{ id: number; indexed: boolean; model: string }>(
      "/notes/" + id + "/index",
      { method: "POST" }
    )
  },
  clearIndex(id: number) {
    return request<{ id: number; indexed: boolean }>(
      "/notes/" + id + "/index",
      { method: "DELETE" }
    )
  },
  search(query: string, semantic: boolean, signal?: AbortSignal) {
    return request<SearchResult>(
      "/search?" +
        new URLSearchParams({
          q: query,
          resume: "false",
          semantic: String(semantic),
        }),
      { signal }
    )
  },
  setSemantic(semantic: boolean) {
    return send<{ semantic: boolean }>("/preferences", "PUT", { semantic })
  },
  suggestions(signal?: AbortSignal) {
    return request<MemorySuggestion[]>("/suggestions", { signal })
  },
  acceptSuggestion(
    id: number,
    review: { kind: MemoryKind; scope: MemoryScope }
  ) {
    return send<MemoryNote>("/suggestions/" + id + "/accept", "POST", review)
  },
  dismissSuggestion(id: number) {
    return request<{ id: number; status: string }>(
      "/suggestions/" + id + "/dismiss",
      { method: "POST" }
    )
  },
  duplicates(signal?: AbortSignal) {
    return request<DuplicateGroup[]>("/duplicates", { signal })
  },
  conflicts(signal?: AbortSignal) {
    return request<MemoryConflict[]>("/conflicts", { signal })
  },
}

/**
 * Bulk import still uses the assistant endpoint because the memory router only
 * exposes single-note writes. The imported notes are regular memory notes and
 * are never indexed until the user opts each one in.
 */
export function importNotes(notes: MemoryDraft[]) {
  return apiRequest<{ added: number }>("/api/assistant/import", {
    method: "POST",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ notes }),
  })
}
