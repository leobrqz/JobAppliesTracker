import { render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { JobWorkspaceDialog } from "@/components/JobWorkspaceDialog"
import * as actionsService from "@/services/actions.service"
import type { ActionResponse, ContactResponse } from "@/types"

const { mockActions, mockContacts, mockRefetchActions, mockRefetchContacts } = vi.hoisted(() => ({
  mockActions: [
    {
      id: 3,
      application_id: 1,
      contact_id: 5,
      title: "Send salary expectation",
      description: "Include the range discussed",
      status: "open",
      priority: "high",
      due_at: "2020-01-01T23:59:00",
      remind_at: "2019-12-31T09:00:00",
      completed_at: null,
      checklist: [
        {
          id: 11,
          action_id: 3,
          label: "Review CV",
          done: false,
          position: 0,
          created_at: "2020-01-01T00:00:00",
          updated_at: "2020-01-01T00:00:00",
        },
      ],
      created_at: "2020-01-01T00:00:00",
      updated_at: "2020-01-01T00:00:00",
    },
  ] as ActionResponse[],
  mockContacts: [
    {
      id: 5,
      application_id: 1,
      name: "Ana Recruiter",
      role: "recruiter",
      email: "ana@acme.test",
      phone: null,
      linkedin_url: "https://linkedin.com/in/ana",
      notes: null,
      created_at: "2020-01-01T00:00:00",
      updated_at: "2020-01-01T00:00:00",
    },
  ] as ContactResponse[],
  mockRefetchActions: vi.fn(),
  mockRefetchContacts: vi.fn(),
}))

vi.mock("@/hooks/useActions", () => ({
  useActions: () => ({
    data: mockActions,
    isLoading: false,
    error: null,
    refetch: mockRefetchActions,
  }),
}))

vi.mock("@/hooks/useContacts", () => ({
  useContacts: () => ({
    data: mockContacts,
    isLoading: false,
    error: null,
    refetch: mockRefetchContacts,
  }),
}))

vi.mock("@/services/actions.service", () => ({
  createAction: vi.fn(),
  updateAction: vi.fn(),
  deleteAction: vi.fn(),
  addChecklistItem: vi.fn(),
  updateChecklistItem: vi.fn(),
  deleteChecklistItem: vi.fn(),
}))

vi.mock("@/services/contacts.service", () => ({
  createContact: vi.fn(),
  updateContact: vi.fn(),
  deleteContact: vi.fn(),
}))

vi.mock("sonner", () => ({
  toast: { error: vi.fn(), success: vi.fn() },
}))

function renderDialog() {
  return render(
    <JobWorkspaceDialog
      applicationId={1}
      applicationLabel="Backend Dev — Acme"
      open
      onOpenChange={() => {}}
    />,
  )
}

describe("JobWorkspaceDialog", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
  })

  it("shows actions, deadline, overdue state and linked contacts", () => {
    renderDialog()

    expect(screen.getByText("Send salary expectation")).toBeInTheDocument()
    expect(screen.getByText("Overdue")).toBeInTheDocument()
    expect(screen.getByText("Include the range discussed")).toBeInTheDocument()
    expect(screen.getByText("Ana Recruiter")).toBeInTheDocument()
    expect(screen.getByRole("link", { name: /ana@acme.test/i })).toHaveAttribute(
      "href",
      "mailto:ana@acme.test",
    )
    expect(screen.getByRole("link", { name: /profile/i })).toHaveAttribute(
      "href",
      "https://linkedin.com/in/ana",
    )
  })

  it("marks an action as done through the checkbox", async () => {
    const user = userEvent.setup()
    vi.mocked(actionsService.updateAction).mockResolvedValue({ data: null, error: null } as never)

    renderDialog()
    await user.click(screen.getByRole("checkbox", { name: /mark send salary expectation as done/i }))

    await waitFor(() => {
      expect(actionsService.updateAction).toHaveBeenCalledWith(3, { status: "done" })
    })
    expect(mockRefetchActions).toHaveBeenCalled()
  })

  it("expands the checklist, ticks an item and adds a new one", async () => {
    const user = userEvent.setup()
    vi.mocked(actionsService.updateChecklistItem).mockResolvedValue({ data: null, error: null } as never)
    vi.mocked(actionsService.addChecklistItem).mockResolvedValue({ data: null, error: null } as never)

    renderDialog()
    await user.click(screen.getByRole("button", { name: /show checklist for send salary expectation/i }))

    await user.click(screen.getByRole("checkbox", { name: "Review CV" }))
    await waitFor(() => {
      expect(actionsService.updateChecklistItem).toHaveBeenCalledWith(3, 11, { done: true })
    })

    const input = screen.getByRole("textbox", { name: /new checklist item/i })
    await user.type(input, "Send follow-up{Enter}")
    await waitFor(() => {
      expect(actionsService.addChecklistItem).toHaveBeenCalledWith(3, { label: "Send follow-up" })
    })
    expect(mockRefetchActions).toHaveBeenCalled()
  })

  it("creates an action with an end-of-day deadline", async () => {
    const user = userEvent.setup()
    vi.mocked(actionsService.createAction).mockResolvedValue({ data: null, error: null } as never)

    renderDialog()
    await user.click(screen.getByRole("button", { name: /new action/i }))

    const dialog = await screen.findByRole("dialog", { name: /new action/i })
    await user.type(within(dialog).getByLabelText(/^title$/i), "Confirm interview")
    await user.type(within(dialog).getByLabelText(/deadline/i), "2026-12-20")
    await user.type(within(dialog).getByLabelText(/^checklist$/i), "Print CV")
    await user.click(within(dialog).getByRole("button", { name: /create action/i }))

    await waitFor(() => {
      expect(actionsService.createAction).toHaveBeenCalledWith(
        expect.objectContaining({
          application_id: 1,
          title: "Confirm interview",
          due_at: "2026-12-20T23:59:00",
          checklist: ["Print CV"],
        }),
      )
    })
  })
})
