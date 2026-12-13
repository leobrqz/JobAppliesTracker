import { expect, test } from "@playwright/test"

function localIso(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0")
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:00`
}

test("a due reminder appears in-app and in the reminder bell", async ({ page, request }) => {
  const applications = await request.get("http://localhost:8000/api/applications/")
  expect(applications.ok()).toBeTruthy()
  const application = (await applications.json())[0]
  const reminderAt = localIso(new Date(Date.now() - 60_000))
  const dueAt = localIso(new Date(Date.now() + 3 * 86_400_000)).slice(0, 10)

  const created = await request.post("http://localhost:8000/api/actions/", {
    data: {
      application_id: application.id,
      title: "E2E follow-up",
      due_at: `${dueAt}T23:59:00`,
      remind_at: reminderAt,
      priority: "high",
    },
  })
  expect(created.status()).toBe(201)
  const action = await created.json()

  try {
    await page.goto("/applications")
    await expect(page.getByText("Reminder: E2E follow-up")).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole("button", { name: /Reminders, 1 due/i })).toBeVisible()

    await page.getByRole("button", { name: /Reminders, 1 due/i }).click()
    await expect(page.getByText("E2E follow-up", { exact: true })).toBeVisible()
    await expect(page.getByText(/keep jobtracker open to receive reminders/i)).toBeVisible()

    await page.reload()
    await expect(page.getByRole("button", { name: /Reminders, 1 due/i })).toBeVisible()
    await expect(page.getByText("Reminder: E2E follow-up")).toHaveCount(0)
  } finally {
    await request.delete(`http://localhost:8000/api/actions/${action.id}`)
  }
})
