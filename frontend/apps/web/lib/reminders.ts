import type { ActionResponse } from "@/types"

const NOTIFIED_KEY = "jat.reminder-notified.v1"
const MAX_NOTIFIED = 500
const UPCOMING_WINDOW_MS = 7 * 24 * 60 * 60 * 1000

// A private window or a full quota can make localStorage throw. This session
// set keeps dedupe working so a reminder is never toasted on every poll.
const memoryNotified = new Set<string>()

export type NotificationState = "unsupported" | "default" | "granted" | "denied"

export interface ReminderEntry {
  action: ActionResponse
  applicationLabel: string | null
}

export function getNotificationState(): NotificationState {
  if (typeof window === "undefined" || typeof window.Notification === "undefined") {
    return "unsupported"
  }
  return window.Notification.permission
}

export function reminderKey(action: Pick<ActionResponse, "id" | "remind_at">): string {
  return `${action.id}|${action.remind_at ?? ""}`
}

export function isReminderDue(
  action: Pick<ActionResponse, "status" | "remind_at">,
  now: number = Date.now(),
): boolean {
  if (action.status !== "open" || !action.remind_at) return false
  const time = new Date(action.remind_at).getTime()
  return Number.isFinite(time) && time <= now
}

export function isReminderUpcoming(
  action: Pick<ActionResponse, "status" | "remind_at">,
  now: number = Date.now(),
  windowMs: number = UPCOMING_WINDOW_MS,
): boolean {
  if (action.status !== "open" || !action.remind_at) return false
  const time = new Date(action.remind_at).getTime()
  return Number.isFinite(time) && time > now && time <= now + windowMs
}

export function sortReminders(entries: ReminderEntry[]): ReminderEntry[] {
  return [...entries].sort((left, right) => {
    const a = new Date(left.action.remind_at ?? 0).getTime()
    const b = new Date(right.action.remind_at ?? 0).getTime()
    return a - b
  })
}

function readNotified(): Record<string, number> {
  if (typeof window === "undefined") return {}
  try {
    const raw = window.localStorage.getItem(NOTIFIED_KEY)
    if (!raw) return {}
    const parsed: unknown = JSON.parse(raw)
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {}
    const out: Record<string, number> = {}
    for (const [key, value] of Object.entries(parsed as Record<string, unknown>)) {
      if (typeof value === "number" && Number.isFinite(value)) out[key] = value
    }
    return out
  } catch {
    return {}
  }
}

function writeNotified(values: Record<string, number>): void {
  if (typeof window === "undefined") return
  try {
    const keys = Object.keys(values).sort((left, right) => values[left]! - values[right]!)
    for (const key of keys.slice(0, Math.max(0, keys.length - MAX_NOTIFIED))) {
      delete values[key]
    }
    window.localStorage.setItem(NOTIFIED_KEY, JSON.stringify(values))
  } catch {
    // Storage can be full or disabled; reminders still show in-app.
  }
}

export function wasReminderNotified(key: string): boolean {
  return memoryNotified.has(key) || key in readNotified()
}

export function markReminderNotified(key: string, now: number = Date.now()): void {
  memoryNotified.add(key)
  const values = readNotified()
  values[key] = now
  writeNotified(values)
}

export function forgetReminderNotification(key: string): void {
  memoryNotified.delete(key)
  const values = readNotified()
  if (!(key in values)) return
  delete values[key]
  writeNotified(values)
}

export function pruneReminderNotifications(activeKeys: Iterable<string>): void {
  const active = new Set(activeKeys)
  for (const key of [...memoryNotified]) {
    if (!active.has(key)) memoryNotified.delete(key)
  }
  const values = readNotified()
  let changed = false
  for (const key of Object.keys(values)) {
    if (!active.has(key)) {
      delete values[key]
      changed = true
    }
  }
  if (changed) writeNotified(values)
}

export function emitRemindersChanged(): void {
  if (typeof window === "undefined") return
  window.dispatchEvent(new Event("jat:reminders-changed"))
}

export const REMINDER_CHECK_INTERVAL_MS = 60_000
