import { expect, test } from "@playwright/test"

test.beforeEach(async ({ page }) => {
  await page.goto("/applications")
  await expect(page.getByRole("heading", { name: "Applications" })).toBeVisible()
})

test("board view groups applications by stage and moves a card", async ({ page }) => {
  await page.getByRole("button", { name: "Board" }).click()

  const board = page.getByRole("region", { name: "Applications Kanban board" })
  await expect(board).toBeVisible()
  await expect(page.getByRole("heading", { name: "application", exact: true })).toBeVisible()
  await expect(page.getByRole("heading", { name: "interview", exact: true })).toBeVisible()
  await expect(board.getByText("Product Designer")).toBeVisible()

  const backendCard = board
    .getByRole("listitem")
    .filter({ hasText: "Backend Developer" })
    .first()
  await expect(backendCard).toBeVisible()
  await backendCard.getByRole("button", { name: /move Backend Developer to next stage/i }).click()
  await expect(page.getByText(/Backend Developer moved to assessment/i)).toBeVisible()

  await page.reload()
  await expect(page.getByRole("button", { name: "Board" })).toHaveAttribute("aria-pressed", "true")
  await expect(
    page
      .getByRole("region", { name: "Applications Kanban board" })
      .getByRole("listitem")
      .filter({ hasText: "Backend Developer" })
      .first(),
  ).toBeVisible()
})

test("CSV export and ZIP backup endpoints answer with downloads", async ({ page }) => {
  const csv = await page.request.get("http://localhost:8000/api/data/export.csv")
  expect(csv.status()).toBe(200)
  expect(csv.headers()["content-type"]).toContain("text/csv")
  expect(csv.headers()["content-disposition"]).toContain("applications.csv")
  expect(await csv.text()).toContain("job_title")

  const backup = await page.request.get("http://localhost:8000/api/data/backup")
  expect(backup.status()).toBe(200)
  expect(backup.headers()["content-type"]).toBe("application/zip")
  const bytes = await backup.body()
  expect(bytes.subarray(0, 2).toString()).toBe("PK")
})

test("settings restore accepts a real backup and reports counts", async ({ page }) => {
  const backup = await page.request.get("http://localhost:8000/api/data/backup")
  const buffer = await backup.body()

  await page.goto("/settings")
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible()

  const card = page.locator("#data-management")
  await card.getByLabel("Backup ZIP file").setInputFiles({
    name: "e2e-backup.zip",
    mimeType: "application/zip",
    buffer,
  })
  await card.getByLabel(/I understand this replaces/i).check()
  await card.getByRole("button", { name: "Restore backup" }).click()
  await page.getByRole("button", { name: "Restore", exact: true }).click()

  await expect(card.getByRole("status")).toContainText(/Restored \d+ application/i)
  await expect(card.getByRole("status")).toContainText(/Safety copy:/i)
})
