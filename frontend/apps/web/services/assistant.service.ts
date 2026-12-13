import { apiRequest } from "./api-client"
import type { DashboardSummary } from "@/types"
import type { ProviderOption, ModelChoice } from "./studio.service"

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
  threads: Thread[]
  streaming?: boolean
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
  version?: number
  extra?: Results
  attachments?: (ResumeRef & { kind?: string; title?: string })[]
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
    link?: { job: string; resume?: string; previous?: string | null; status: string }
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

export type Thread = {id:string;title:string;pinned?:boolean;parent?:string}
export type Mention = {kind:"job"|"resume"|"experience"|"project"; id:number; title:string}
export type ChatFile = {name:string;text:string}
export type Branch = {thread:string|null;turns:Turn[]}
export type ToolStep = {id:string;name:string;status:"running"|"done"|"error";summary?:string}
export type Source = {id:number;title:string;kind:string}
export type Results = {
 tools?: ToolStep[]
 sources?: Source[]
 jobs?: {total:number; items:{id:number;role:string;company:string|null;status:string;stage:string;mode:string;date:string;resume_id:number|null}[]}
 metrics?:DashboardSummary
 usage?:{input_tokens:number;output_tokens:number;cost_usd:number|null}
 mentions?: Mention[]
 files?: {name:string}[]
}

const API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "")
export const streamUrl = API_BASE + "/api/assistant/stream"

export function extractFile(file:File, choice?: ModelChoice){
 const body = new FormData()
 body.set("file",file)
 if(choice) for (const [key,value] of Object.entries(choice)) if(value) body.set(key,value)
 return apiRequest<ChatFile>("/api/assistant/files",{method:"POST",body})
}
