export type ScoreTone = "strong" | "good" | "partial" | "weak" | "none"

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—"
  const rounded = Math.round(value * 10) / 10
  return `${Number.isInteger(rounded) ? rounded : rounded.toFixed(1)}%`
}

export function formatDays(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—"
  const rounded = Math.round(value * 10) / 10
  return `${Number.isInteger(rounded) ? rounded : rounded.toFixed(1)}d`
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—"
  const date = new Date(`${value}T00:00:00`)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  })
}

export function titleCase(value: string): string {
  const cleaned = value.replaceAll("_", " ").trim()
  if (!cleaned) return ""
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1)
}

export function scoreTone(score: number | null | undefined): ScoreTone {
  if (score === null || score === undefined) return "none"
  if (score >= 80) return "strong"
  if (score >= 65) return "good"
  if (score >= 50) return "partial"
  return "weak"
}

export function verdictLabel(verdict: string): string {
  return verdict.charAt(0).toUpperCase() + verdict.slice(1)
}
