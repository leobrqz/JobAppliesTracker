import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { JobCaptureDialog } from "@/app/applications/JobCaptureDialog"
import * as applicationsService from "@/services/applications.service"
import * as captureService from "@/services/job-capture.service"

const preview = {
  url: "https://acme.test/jobs/1",
  final_url: "https://acme.test/jobs/1",
  source: "json-ld",
  fields: {
    job_title: "Backend Engineer",
    company: "Acme",
    location: "Remote",
    work_mode: "remote",
    contract_type: "full-time",
    seniority: "senior",
    salary: "12000",
    salary_currency: "BRL",
    pay_period: "monthly",
    platform_id: 1,
    platform_name: "Direct",
    status: "saved",
    current_stage: "application",
  },
  description: "Build APIs with Python.",
  warnings: [],
  duplicates: [],
}

vi.mock("@/services/job-capture.service", () => ({
  previewJobUrl: vi.fn(),
}))
vi.mock("@/services/applications.service", () => ({
  createApplication: vi.fn(),
}))
vi.mock("@/hooks/usePlatforms", () => ({
  usePlatforms: () => ({
    data: [{ id: 1, name: "Direct" }],
    isLoading: false,
    error: null,
  }),
}))
vi.mock("@/hooks/useCompanies", () => ({
  useCompanies: () => ({ data: [], isLoading: false, error: null }),
}))
vi.mock("@/hooks/useStages", () => ({
  useStages: () => ({
    data: [{ id: 1, name: "application", position: 0, count: 0 }],
    isLoading: false,
    error: null,
  }),
}))
vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}))

describe("JobCaptureDialog", () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it("previews a URL, keeps fields editable and saves the copied description", async () => {
    const user = userEvent.setup()
    vi.mocked(captureService.previewJobUrl).mockResolvedValue({ data: preview, error: null })
    vi.mocked(applicationsService.createApplication).mockResolvedValue({
      data: { id: 99 } as never,
      error: null,
    })
    const onSuccess = vi.fn()

    render(<JobCaptureDialog open onOpenChange={() => {}} onSuccess={onSuccess} />)

    await user.type(screen.getByLabelText(/job posting url/i), "https://acme.test/jobs/1")
    await user.click(screen.getByRole("button", { name: /^analyze$/i }))

    await waitFor(() =>
      expect(screen.getByLabelText(/job title/i)).toHaveValue("Backend Engineer"),
    )
    expect(screen.getByLabelText(/job description/i)).toHaveValue("Build APIs with Python.")
    expect(screen.getByLabelText(/company/i)).toHaveValue("Acme")

    await user.click(screen.getByRole("button", { name: /save job/i }))

    await waitFor(() => expect(applicationsService.createApplication).toHaveBeenCalledTimes(1))
    const payload = vi.mocked(applicationsService.createApplication).mock.calls[0]![0]
    expect(payload.application_url).toBe("https://acme.test/jobs/1")
    expect(payload.job_description).toBe("Build APIs with Python.")
    expect(payload.job_title).toBe("Backend Engineer")
    expect(payload.salary).toBe("12000")
    expect(onSuccess).toHaveBeenCalled()
  })
})
