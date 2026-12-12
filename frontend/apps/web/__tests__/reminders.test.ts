import { beforeEach, describe, expect, it } from "vitest"
import {
  forgetReminderNotification,
  getNotificationState,
  isReminderDue,
  isReminderUpcoming,
  markReminderNotified,
  pruneReminderNotifications,
  reminderKey,
  wasReminderNotified,
} from "@/lib/reminders"
import type { ActionResponse } from "@/types"

const base = {
  id: 7,
  status: "open",
  remind_at: "2026-12-15T09:00:00",
} as Pick<ActionResponse, "id" | "status" | "remind_at">

describe("reminder timing", () => {
  it("treats an open action as due once remind_at has passed", () => {
    const now = new Date("2026-12-15T09:00:01").getTime()
    expect(isReminderDue(base, now)).toBe(true)
    expect(isReminderDue(base, new Date("2026-12-15T08:59:59").getTime())).toBe(false)
  })

  it("ignores done, cancelled and reminder-less actions", () => {
    const now = new Date("2026-12-16T00:00:00").getTime()
    expect(isReminderDue({ ...base, status: "done" }, now)).toBe(false)
    expect(isReminderDue({ ...base, status: "cancelled" }, now)).toBe(false)
    expect(isReminderDue({ ...base, remind_at: null }, now)).toBe(false)
  })

  it("lists reminders in the next seven days as upcoming, not due", () => {
    const now = new Date("2026-12-14T00:00:00").getTime()
    const soon = { ...base, remind_at: "2026-12-15T09:00:00" }
    const far = { ...base, remind_at: "2026-12-30T09:00:00" }
    expect(isReminderUpcoming(soon, now)).toBe(true)
    expect(isReminderDue(soon, now)).toBe(false)
    expect(isReminderUpcoming(far, now)).toBe(false)
  })
})

describe("reminder notification bookkeeping", () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it("keys dedupe by action and reminder time", () => {
    const first = reminderKey({ id: 1, remind_at: "2026-12-15T09:00:00" })
    const changed = reminderKey({ id: 1, remind_at: "2026-12-15T10:00:00" })
    expect(first).not.toBe(changed)
  })

  it("remembers a notification once and can forget it", () => {
    const key = reminderKey(base)
    expect(wasReminderNotified(key)).toBe(false)
    markReminderNotified(key)
    expect(wasReminderNotified(key)).toBe(true)
    forgetReminderNotification(key)
    expect(wasReminderNotified(key)).toBe(false)
  })

  it("prunes notifications that are no longer active", () => {
    const kept = reminderKey({ id: 1, remind_at: "2026-12-15T09:00:00" })
    const stale = reminderKey({ id: 2, remind_at: "2026-12-15T09:00:00" })
    markReminderNotified(kept)
    markReminderNotified(stale)
    pruneReminderNotifications([kept])
    expect(wasReminderNotified(kept)).toBe(true)
    expect(wasReminderNotified(stale)).toBe(false)
  })
})

describe("notification permission detection", () => {
  it("reports unsupported when the API is absent", () => {
    const original = Object.getOwnPropertyDescriptor(window, "Notification")
    Object.defineProperty(window, "Notification", { configurable: true, value: undefined })
    expect(getNotificationState()).toBe("unsupported")
    if (original) Object.defineProperty(window, "Notification", original)
  })

  it("reports the browser permission", () => {
    const original = Object.getOwnPropertyDescriptor(window, "Notification")
    Object.defineProperty(window, "Notification", {
      configurable: true,
      value: { permission: "denied", requestPermission: async () => "denied" },
    })
    expect(getNotificationState()).toBe("denied")
    if (original) Object.defineProperty(window, "Notification", original)
  })
})
