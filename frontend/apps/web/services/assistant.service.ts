import { apiRequest } from "./api-client"
import type { ProviderOption } from "./studio.service"

export const kinds = {
  achievement: "Achievement",
  project: "Project",
  background: "Background",
  preference: "Preference",
  writing: "Writing style",
}
export const scopes = {
  resume: "Chat & resumes",
  chat: "Chat only",
  private: "Private",
}
export type Note = {
  text: string
  kind: keyof typeof kinds
  scope: keyof typeof scopes
}
export type Memory = Note & {
  id: number
  version: number
  source: string
  updated_at: string
}
export type Threads = {
  providers: ProviderOption[]
  resumes?: ResumeRef[]
  threads: { id: string; title: string }[]
}
export type ResumeRef = { id: number; name: string }
export const actions = {
  draft_resume: "Resume draft",
  link_resume: "Link resume",
  save_job: "Save job",
  remember: "Add to knowledge",
  revise: "Update note",
  skill: "Add skill",
  profile: "Update profile",
}
export type Turn = {
  attachments?: ResumeRef[]
  id: number
  thread: string
  question: string
  answer: string
  provider: string
  model?: string
  state: "answered" | "pending" | "applied" | "dismissed"
  proposal?: {
    action: keyof typeof actions
    values: Record<string, string | number>
    previous?: string
    saved?: ResumeRef
    link?: { job: string; resume: string; previous?: string; status: string }
  }
}

export function assistant<T>(
  route: string,
  body?: object,
  method = body ? "POST" : "GET",
  signal?: AbortSignal
) {
  return apiRequest<T>("/api/assistant/" + route, {
    method,
    signal,
    cache: "no-store",
    ...(body
      ? {
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {}),
  })
}

export function saveNote(note: Note, row?: Memory, source = "manual") {
  return row
    ? assistant<Memory>(
        "notes/" + row.id + "?version=" + row.version,
        note,
        "PUT"
      )
    : assistant<Memory>("notes", { ...note, source })
}
