import { act, renderHook, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { useApplications } from "@/hooks/useApplications"
import type { ApiResult } from "@/services/api-client"
import type { ApplicationResponse, ApplicationFilters } from "@/types"

const pending: Array<(value: ApiResult<ApplicationResponse[]>) => void> = []

vi.mock("@/services/applications.service", () => ({
  getApplications: vi.fn(
    () => new Promise<ApiResult<ApplicationResponse[]>>((resolve) => pending.push(resolve)),
  ),
  getApplicationSummaries: vi.fn(
    () => new Promise<ApiResult<ApplicationResponse[]>>((resolve) => pending.push(resolve)),
  ),
}))

function application(id: number, company: string): ApplicationResponse {
  return {
    id,
    platform_id: 1,
    job_title: "Developer",
    company,
    company_id: null,
    salary: null,
    salary_currency: null,
    pay_period: null,
    seniority: null,
    contract_type: null,
    work_mode: null,
    application_url: null,
    status: "active",
    current_stage: "application",
    applied_at: "2026-01-01T00:00:00",
    resume_id: null,
    archived_at: null,
    created_at: "2026-01-01T00:00:00",
    updated_at: "2026-01-01T00:00:00",
  }
}

describe("useApplications", () => {
  beforeEach(() => {
    pending.length = 0
  })

  it("keeps the newest search result when an older response arrives last", async () => {
    const { result, rerender } = renderHook(
      ({ filters }: { filters: ApplicationFilters }) => useApplications(filters),
      { initialProps: { filters: { q: "acme" } } },
    )
    await waitFor(() => expect(pending).toHaveLength(1))

    rerender({ filters: { q: "globex" } })
    await waitFor(() => expect(pending).toHaveLength(2))

    // The second search answers first, then the stale first response lands.
    await act(async () => {
      pending[1]!({ data: [application(2, "Globex")], error: null })
    })
    await act(async () => {
      pending[0]!({ data: [application(1, "Acme")], error: null })
    })

    await waitFor(() => expect(result.current.isLoading).toBe(false))
    expect(result.current.data.map((row) => row.company)).toEqual(["Globex"])
  })
})
