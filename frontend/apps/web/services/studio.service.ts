import { apiRequest } from "./api-client"

export type Provider = "codex" | "openai" | "anthropic"
export type ProviderOption = { id: Provider; model: string }
export type ModelChoice = { provider: Provider; model: string; effort?: string }
export type ModelCatalog = {
  defaultModel: string
  models: {
    id: string
    name: string
    efforts: string[]
    defaultEffort: string | null
    images: boolean
  }[]
}
export type Term = { label: string; weight: number; source: string }
export type Review = {
  score: number
  scores: number[]
  terms: (Term & { proof: string; applied: boolean })[]
  impact: string[]
  tips: { points: number; message: string }[]
  coverage: number
  lang: "pt" | "en"
  providers: ProviderOption[]
}
export type EditorialReview = {
  memory?: string
  draft: string
  assessment: string
  question: string
  alternative: string
}
export type Inputs = {
  job: string
  role: string
  company: string
  lang: string
  cv: string
  terms?: Term[]
}
export type ScanRequest = { scanPages: number; providers: ProviderOption[] }
export type ImportResult = { text: string; scanned?: boolean } | ScanRequest
export type CanvasTemplate = "modern" | "classic"
export type CanvasLayout = string[]

const base = "/api/studio/"
export function studio<T>(route: string, body?: object, signal?: AbortSignal) {
  return apiRequest<T>(
    base + route,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
          signal,
        }
      : { signal }
  )
}

export function scanQuery(choice?: ModelChoice) {
  return choice ? "?" + new URLSearchParams(choice).toString() : ""
}

export function canvasLayout(cv: string, template: CanvasTemplate, signal?: AbortSignal) {
  return studio<CanvasLayout>("canvas/layout", { cv, template, format: "pdf" }, signal)
}

export function importResume(file: File, choice?: ModelChoice) {
  const body = new FormData()
  body.set("file", file)
  return apiRequest<ImportResult>(base + "import" + scanQuery(choice), {
    method: "POST",
    body,
  })
}

export async function exportResume(
  cv: string,
  template: string,
  format: string,
  filename: string
) {
  const response = await fetch(
    (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000") +
      base +
      "export",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cv, template, format }),
    }
  )
  if (!response.ok)
    throw new Error("Export failed. Check the document and try again.")
  const blob = await response.blob()
  return new File([blob], filename + "." + format, { type: blob.type })
}
