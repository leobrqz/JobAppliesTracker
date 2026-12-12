import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { ReminderSettingsCard } from "@/app/settings/ReminderSettingsCard"

const { mockRequestPermission, mockSendTest, mockReminders } = vi.hoisted(() => ({
  mockRequestPermission: vi.fn(),
  mockSendTest: vi.fn(),
  mockReminders: {
    due: [],
    upcoming: [],
    permission: "default",
    lastCheckedAt: null,
    isRefreshing: false,
    error: null,
    refresh: vi.fn(),
    requestPermission: vi.fn(),
    sendTestNotification: vi.fn(),
  },
}))

vi.mock("@/components/ReminderProvider", () => ({
  useReminders: () => mockReminders,
}))

describe("ReminderSettingsCard", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockReminders.permission = "default"
    mockReminders.requestPermission = mockRequestPermission
    mockReminders.sendTestNotification = mockSendTest
  })

  it("asks explicitly and explains the app must stay open", async () => {
    const user = userEvent.setup()
    render(<ReminderSettingsCard />)

    expect(screen.getByText(/checks them every minute while it is open/i)).toBeInTheDocument()
    await user.click(screen.getByRole("button", { name: /enable browser notifications/i }))
    expect(mockRequestPermission).toHaveBeenCalled()
  })

  it("shows the browser-blocked state and keeps in-app reminders available", () => {
    mockReminders.permission = "denied"
    render(<ReminderSettingsCard />)

    expect(screen.getByText(/blocked by the browser/i)).toBeInTheDocument()
    expect(screen.getByText(/in-app reminders still appear/i)).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /enable browser notifications/i })).not.toBeInTheDocument()
  })

  it("offers a test notification when enabled", async () => {
    const user = userEvent.setup()
    mockReminders.permission = "granted"
    render(<ReminderSettingsCard />)

    expect(screen.getByText("Enabled")).toBeInTheDocument()
    await user.click(screen.getByRole("button", { name: /send test/i }))
    expect(mockSendTest).toHaveBeenCalled()
  })
})
