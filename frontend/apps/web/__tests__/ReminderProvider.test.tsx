import { cleanup, render, screen, waitFor } from "@testing-library/react"
import { toast } from "sonner"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ReminderProvider, useReminders } from "@/components/ReminderProvider"
import type { ActionResponse } from "@/types"

const { mockAction, mockGetActions, mockGetLabels, mockPush } = vi.hoisted(() => ({
  mockGetActions: vi.fn(),
  mockGetLabels: vi.fn(),
  mockPush: vi.fn(),
  mockAction: {
    id: 9,
    application_id: 1,
    contact_id: null,
    title: "Follow up with recruiter",
    description: null,
    status: "open",
    priority: "high",
    due_at: "2026-12-16T23:59:00",
    remind_at: "2026-12-10T09:00:00",
    completed_at: null,
    checklist: [],
    created_at: "2026-12-01T00:00:00",
    updated_at: "2026-12-01T00:00:00",
  } as ActionResponse,
}))

vi.mock("@/services/actions.service", () => ({
  getActions: mockGetActions,
  getReminderActions: mockGetActions,
}))

vi.mock("@/services/applications.service", () => ({
  getApplications: vi.fn().mockResolvedValue({ data: [], error: null }),
  getApplicationLabels: mockGetLabels,
}))

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush }),
}))

vi.mock("sonner", () => ({
  toast: vi.fn(),
}))

function Consumer() {
  const { due, upcoming } = useReminders()
  return <p>{`${due.length} due, ${upcoming.length} upcoming`}</p>
}

function installNotification(permission: NotificationPermission) {
  const created: { title: string; body?: string }[] = []
  class FakeNotification {
    static permission = permission
    static requestPermission = vi.fn().mockResolvedValue(permission)
    onclick: (() => void) | null = null
    constructor(title: string, options?: NotificationOptions) {
      created.push({ title, body: options?.body })
    }
    close() {}
  }
  Object.defineProperty(window, "Notification", {
    configurable: true,
    value: FakeNotification,
  })
  return created
}

let actionSequence = 100

describe("ReminderProvider", () => {
  beforeEach(() => {
    localStorage.clear()
    vi.clearAllMocks()
    // The in-memory dedupe survives cleanup by design; use a fresh key per test.
    mockAction.id = actionSequence++
    mockGetActions.mockResolvedValue({ data: [mockAction], error: null })
    mockGetLabels.mockResolvedValue({
      data: [{ id: 1, job_title: "Backend Developer", company: "Acme" }],
      error: null,
    })
  })

  afterEach(() => {
    cleanup()
  })

  it("shows an in-app toast and a system notification when permission is granted", async () => {
    const created = installNotification("granted")
    render(
      <ReminderProvider>
        <Consumer />
      </ReminderProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText("1 due, 0 upcoming")).toBeInTheDocument()
    })
    await waitFor(() => {
      expect(toast).toHaveBeenCalledWith(
        "Reminder: Follow up with recruiter",
        expect.objectContaining({ description: expect.stringContaining("Backend Developer — Acme") }),
      )
    })
    expect(created).toHaveLength(1)
    expect(created[0]!.title).toBe("Reminder: Follow up with recruiter")
  })

  it("does not ask for permission and still shows the in-app toast", async () => {
    const created = installNotification("default")
    render(
      <ReminderProvider>
        <Consumer />
      </ReminderProvider>,
    )

    await waitFor(() => {
      expect(toast).toHaveBeenCalled()
    })
    expect(created).toHaveLength(0)
  })

  it("announces a reminder only once across remounts", async () => {
    installNotification("default")
    const first = render(
      <ReminderProvider>
        <Consumer />
      </ReminderProvider>,
    )
    await waitFor(() => expect(toast).toHaveBeenCalledTimes(1))
    first.unmount()
    vi.mocked(toast).mockClear()

    render(
      <ReminderProvider>
        <Consumer />
      </ReminderProvider>,
    )
    await waitFor(() => {
      expect(screen.getByText("1 due, 0 upcoming")).toBeInTheDocument()
    })
    expect(toast).not.toHaveBeenCalled()
  })
})
