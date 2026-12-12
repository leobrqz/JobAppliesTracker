export const WORK_MODE_LABELS: Record<string, string> = {
  remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On-site",
}

export const WORK_MODE_OPTIONS = ["remote", "hybrid", "onsite"] as const

export const STATUS_OPTIONS = ["saved", "active", "in_progress", "closed", "rejected", "offered"] as const

export const STATUS_LABELS: Record<string, string> = {
  saved: "Saved to apply",
  active: "Active",
  in_progress: "In progress",
  closed: "Closed",
  rejected: "Rejected",
  offered: "Offered",
}

export const STAGE_OPTIONS = [
  "application",
  "screening",
  "interview",
  "assessment",
  "offer",
  "closed",
] as const

export const CONTRACT_SUGGESTIONS = [
  "CLT",
  "PJ",
  "Full-time",
  "Part-time",
  "Internship",
  "Contractor",
  "Temporary",
]

export function workModeLabel(value: string | null | undefined): string | null {
  if (!value) return null
  return WORK_MODE_LABELS[value] ?? value
}

export function statusLabel(value: string): string {
  return value.replace(/_/g, " ")
}
