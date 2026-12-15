"use client"

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react"
import { useRouter } from "next/navigation"
import { toast } from "sonner"
import { getReminderActions } from "@/services/actions.service"
import { getApplicationLabels } from "@/services/applications.service"
import {
  getNotificationState,
  isReminderDue,
  isReminderUpcoming,
  markReminderNotified,
  pruneReminderNotifications,
  reminderKey,
  REMINDER_CHECK_INTERVAL_MS,
  sortReminders,
  wasReminderNotified,
  type NotificationState,
  type ReminderEntry,
} from "@/lib/reminders"
import type { ActionResponse } from "@/types"

const NOTIFY_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000
const MAX_TOASTS = 3

interface ReminderContextValue {
  due: ReminderEntry[]
  upcoming: ReminderEntry[]
  permission: NotificationState
  lastCheckedAt: number | null
  isRefreshing: boolean
  error: string | null
  refresh: () => Promise<void>
  requestPermission: () => Promise<NotificationState>
  sendTestNotification: () => void
}

const ReminderContext = createContext<ReminderContextValue | null>(null)

export function useReminders(): ReminderContextValue {
  const value = useContext(ReminderContext)
  if (value === null) {
    throw new Error("useReminders must be used inside ReminderProvider")
  }
  return value
}

function applicationLabel(application: {
  job_title: string
  company?: string | null
}): string {
  return application.company
    ? `${application.job_title} — ${application.company}`
    : application.job_title
}

function formatMoment(iso: string): string {
  try {
    return new Intl.DateTimeFormat(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    }).format(new Date(iso))
  } catch {
    return iso
  }
}

function notificationBody(entry: ReminderEntry): string {
  const action = entry.action
  const parts: string[] = []
  if (entry.applicationLabel) parts.push(entry.applicationLabel)
  if (action.due_at) parts.push(`Deadline ${formatMoment(action.due_at)}`)
  else parts.push("Open JobTracker to see the details")
  return parts.join(" · ")
}

export function ReminderProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter()
  const [openActions, setOpenActions] = useState<ActionResponse[]>([])
  const [labels, setLabels] = useState<Record<number, string>>({})
  const [permission, setPermission] = useState<NotificationState>("default")
  const [lastCheckedAt, setLastCheckedAt] = useState<number | null>(null)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const refreshing = useRef(false)
  const labelsLoadedAt = useRef(0)

  useEffect(() => {
    setPermission(getNotificationState())
  }, [])

  const refresh = useCallback(async () => {
    if (refreshing.current) return
    refreshing.current = true
    setIsRefreshing(true)
    const result = await getReminderActions()
    if (result.error !== null) {
      setError(result.error)
      setOpenActions([])
      setIsRefreshing(false)
      refreshing.current = false
      return
    }

    setError(null)
    setOpenActions(result.data)
    setLastCheckedAt(Date.now())

    // Application labels make reminders readable ("Backend Developer — Acme").
    // Only the referenced ids are fetched, without descriptions or checklists.
    if (result.data.length > 0 && Date.now() - labelsLoadedAt.current > 5 * 60_000) {
      labelsLoadedAt.current = Date.now()
      const ids = [...new Set(result.data.map((action) => action.application_id))]
      const applications = await getApplicationLabels(ids)
      if (applications.error === null) {
        setLabels(
          Object.fromEntries(
            applications.data.map((application) => [application.id, applicationLabel(application)]),
          ),
        )
      }
    }

    setIsRefreshing(false)
    refreshing.current = false
  }, [])

  useEffect(() => {
    void refresh()
    const interval = window.setInterval(() => void refresh(), REMINDER_CHECK_INTERVAL_MS)
    const onFocus = () => void refresh()
    const onVisible = () => {
      setPermission(getNotificationState())
      if (document.visibilityState === "visible") void refresh()
    }
    const onChanged = () => void refresh()
    window.addEventListener("focus", onFocus)
    document.addEventListener("visibilitychange", onVisible)
    window.addEventListener("jat:reminders-changed", onChanged)
    return () => {
      window.clearInterval(interval)
      window.removeEventListener("focus", onFocus)
      document.removeEventListener("visibilitychange", onVisible)
      window.removeEventListener("jat:reminders-changed", onChanged)
    }
  }, [refresh])

  const due = useMemo(
    () =>
      sortReminders(
        openActions
          .filter((action) => isReminderDue(action))
          .map((action) => ({ action, applicationLabel: labels[action.application_id] ?? null })),
      ),
    [openActions, labels],
  )

  const upcoming = useMemo(
    () =>
      sortReminders(
        openActions
          .filter((action) => isReminderUpcoming(action))
          .map((action) => ({ action, applicationLabel: labels[action.application_id] ?? null })),
      ),
    [openActions, labels],
  )

  // Announce each reminder once. The key includes remind_at, so editing the
  // reminder time makes it eligible again. The in-app toast is always shown;
  // the OS notification is an opt-in extra when the browser allows it.
  useEffect(() => {
    if (typeof window === "undefined" || due.length === 0) return
    const now = Date.now()
    const fresh = due.filter((entry) => {
      const key = reminderKey(entry.action)
      if (wasReminderNotified(key)) return false
      const at = new Date(entry.action.remind_at ?? 0).getTime()
      if (Number.isFinite(at) && now - at > NOTIFY_MAX_AGE_MS) {
        markReminderNotified(key, now)
        return false
      }
      return true
    })
    if (fresh.length === 0) return

    for (const entry of fresh) {
      markReminderNotified(reminderKey(entry.action), now)
    }

    for (const entry of fresh.slice(0, MAX_TOASTS)) {
      const action = entry.action
      toast(`Reminder: ${action.title}`, {
        description: [entry.applicationLabel, action.due_at ? `Deadline ${formatMoment(action.due_at)}` : null]
          .filter(Boolean)
          .join(" · "),
        duration: 12_000,
        action: { label: "Open", onClick: () => router.push("/applications") },
      })
      if (getNotificationState() === "granted") {
        try {
          const notification = new window.Notification(`Reminder: ${action.title}`, {
            body: notificationBody(entry),
            tag: reminderKey(action),
            requireInteraction: false,
          })
          notification.onclick = () => {
            window.focus()
            router.push("/applications")
            notification.close()
          }
        } catch {
          // Some embedded browsers expose Notification but refuse to construct it.
        }
      }
    }
    if (fresh.length > MAX_TOASTS) {
      toast(`${fresh.length - MAX_TOASTS} more reminders are due`, {
        description: "Open the bell in the sidebar to review them.",
        duration: 12_000,
      })
    }

    // Drop stale dedupe keys from old maintenances so storage does not grow.
    pruneReminderNotifications(due.map((entry) => reminderKey(entry.action)))
  }, [due, router])

  const requestPermission = useCallback(async (): Promise<NotificationState> => {
    if (getNotificationState() === "unsupported") {
      setPermission("unsupported")
      return "unsupported"
    }
    try {
      const result = await window.Notification.requestPermission()
      setPermission(result)
      return result
    } catch {
      const current = getNotificationState()
      setPermission(current)
      return current
    }
  }, [])

  const sendTestNotification = useCallback(() => {
    const state = getNotificationState()
    setPermission(state)
    toast("Test reminder", {
      description: "This is how an in-app reminder appears while JobTracker is open.",
      duration: 8_000,
    })
    if (state !== "granted") return
    try {
      new window.Notification("JobTracker reminders are on", {
        body: "Browser notifications only fire while JobTracker is open in a tab.",
        tag: "jat-test-notification",
      })
    } catch {
      // The in-app toast above still proved the reminder path.
    }
  }, [])

  const value = useMemo(
    () => ({
      due,
      upcoming,
      permission,
      lastCheckedAt,
      isRefreshing,
      error,
      refresh,
      requestPermission,
      sendTestNotification,
    }),
    [due, upcoming, permission, lastCheckedAt, isRefreshing, error, refresh, requestPermission, sendTestNotification],
  )

  return <ReminderContext.Provider value={value}>{children}</ReminderContext.Provider>
}
