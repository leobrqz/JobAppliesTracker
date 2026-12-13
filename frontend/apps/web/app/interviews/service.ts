import { apiRequest } from "@/services/api-client"

export type Provider = "offline" | "codex" | "openai" | "anthropic"
export type Kind = "technical" | "behavioral" | "mixed"
export type Mode = "practice" | "actual"

export type ProviderOption = { id: string; model: string }
export type Choice = { provider: string; model: string; effort?: string }

export type JobRef = {
  id: number
  role: string
  company: string
  description: string
}

export type Answer = {
  id: number
  answer: string
  feedback: string | null
  score: number | null
  updated_at: string | null
}

export type Question = {
  id: number
  kind: "technical" | "behavioral"
  topic: string
  question: string
  guidance: string | null
  source: string
  answer: Answer | null
}

export type LogQuestion = {
  kind: "technical" | "behavioral"
  topic: string
  question: string
  answer?: string
  feedback?: string
  score?: number
}

export type SessionSummary = {
  id: number
  application_id: number | null
  role: string
  company: string
  kind: Kind
  mode: Mode
  status: string
  created_at: string | null
  updated_at: string | null
  question_count: number
}

export type SessionDetail = SessionSummary & { questions: Question[] }

export type HistoryEntry = {
  id: number
  role: string
  company: string
  kind: "technical" | "behavioral"
  mode: Mode
  topic: string
  question: string
  answer: string | null
  score: number | null
  created_at: string | null
}

export type Workspace = {
  providers: ProviderOption[]
  jobs: JobRef[]
  sessions: SessionSummary[]
}

export type StarResult = {
  question: string
  answer: string
  tip: string
  source: string
}

export type SalaryResult = {
  role: string
  company: string
  range: string
  script: string
  tips: string
  source: string
}

export type FollowupResult = {
  kind: "thank_you" | "check_in"
  role: string
  company: string
  subject: string
  body: string
  source: string
}

export function interviews<T>(
  route: string,
  body?: object,
  method = body ? "POST" : "GET"
) {
  return apiRequest<T>("/api/interviews" + route, body
    ? {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }
    : { method, cache: "no-store" })
}
