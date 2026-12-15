import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { UpdateCard } from "@/app/settings/UpdateCard"
import type { UpdateStatus } from "@/services/update.service"

const { mockGetStatus, mockCheck, mockInstall } = vi.hoisted(() => ({
  mockGetStatus: vi.fn(),
  mockCheck: vi.fn(),
  mockInstall: vi.fn(),
}))

vi.mock("@/services/update.service", () => ({
  getUpdateStatus: mockGetStatus,
  checkForUpdate: mockCheck,
  installUpdate: mockInstall,
}))

function status(overrides: Partial<UpdateStatus> = {}): UpdateStatus {
  return {
    status: "up_to_date",
    message: "You're using the latest version.",
    error: null,
    current_version: "0.3.0",
    latest_version: "0.3.0",
    update_available: false,
    release_url: "https://github.com/leobrqz/JobAppliesTracker/releases/tag/v0.3.0",
    releases_url: "https://github.com/leobrqz/JobAppliesTracker/releases",
    manual_update_url: "https://github.com/leobrqz/JobAppliesTracker/releases/latest",
    tag: null,
    asset: null,
    sha256: null,
    size: null,
    published_at: null,
    progress: 0,
    last_checked: "2026-12-14T12:00:00Z",
    checking: false,
    installing: false,
    portable: true,
    platform: "windows-x64",
    ...overrides,
  }
}

describe("UpdateCard", () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it("shows the installed version and up-to-date state", async () => {
    mockGetStatus.mockResolvedValue({ data: status(), error: null })
    render(<UpdateCard />)
    expect(await screen.findByText("v0.3.0")).toBeInTheDocument()
    expect(screen.getByText(/you're up to date/i)).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /check for updates/i })).toBeEnabled()
    expect(screen.queryByRole("button", { name: /update to v/i })).not.toBeInTheDocument()
  })

  it("offers a one-click update and installs the verified release", async () => {
    const user = userEvent.setup()
    mockGetStatus.mockResolvedValue({
      data: status({
        status: "available",
        update_available: true,
        latest_version: "0.4.0",
        message: "Version 0.4.0 is available.",
      }),
      error: null,
    })
    mockInstall.mockResolvedValue({
      data: status({
        status: "downloading",
        update_available: true,
        latest_version: "0.4.0",
        installing: true,
        progress: 0,
        message: "Downloading version 0.4.0…",
      }),
      error: null,
    })
    mockGetStatus.mockResolvedValueOnce({
      data: status({
        status: "available",
        update_available: true,
        latest_version: "0.4.0",
        message: "Version 0.4.0 is available.",
      }),
      error: null,
    })
    render(<UpdateCard />)
    const button = await screen.findByRole("button", { name: /update to v0\.4\.0 and restart/i })
    await user.click(button)
    await waitFor(() => expect(mockInstall).toHaveBeenCalledTimes(1))
  })

  it("shows an offline-friendly check error without hiding manual download", async () => {
    const user = userEvent.setup()
    mockGetStatus.mockResolvedValue({
      data: status({ status: "error", error: "Could not reach GitHub.", message: "Could not reach GitHub." }),
      error: null,
    })
    mockCheck.mockResolvedValue({ data: null, error: "Network error" })
    render(<UpdateCard />)
    expect(await screen.findByText("Could not reach GitHub.")).toBeInTheDocument()
    expect(screen.getByRole("link", { name: /manual download/i })).toHaveAttribute(
      "href",
      "https://github.com/leobrqz/JobAppliesTracker/releases/latest"
    )
    await user.click(screen.getByRole("button", { name: /check for updates/i }))
    expect(await screen.findByText("Network error")).toBeInTheDocument()
  })

  it("explains that automatic install needs the portable build in development", async () => {
    mockGetStatus.mockResolvedValue({ data: status({ portable: false }), error: null })
    render(<UpdateCard />)
    expect(await screen.findByText(/development mode/i)).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /update to v/i })).not.toBeInTheDocument()
  })
})
