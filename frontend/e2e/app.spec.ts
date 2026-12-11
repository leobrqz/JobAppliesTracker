import { expect, test } from "@playwright/test"

test.beforeEach(async ({ page }) => {
  await page.goto("/applications")
  await expect(page.getByRole("heading", { name: "Applications" })).toBeVisible()
})

test("spreadsheet lists the pipeline with the new columns", async ({ page }) => {
  const headers = page.getByRole("columnheader")
  await expect(headers.filter({ hasText: "Company" })).toBeVisible()
  await expect(headers.filter({ hasText: "Role" })).toBeVisible()
  await expect(headers.filter({ hasText: "Work mode" })).toBeVisible()
  await expect(headers.filter({ hasText: "Regime" })).toBeVisible()

  await expect(page.getByText("Acme")).toBeVisible()
  await expect(page.getByText("Product Designer")).toBeVisible()
  await expect(page.getByText("Hybrid", { exact: true })).toBeVisible()
  await expect(page.getByText("PJ", { exact: true })).toBeVisible()

  await page.screenshot({ path: "e2e/artifacts/applications.png", fullPage: true })
})

test("search narrows the table and clearing it restores the rows", async ({ page }) => {
  const search = page.getByLabel("Search")
  await search.fill("globex")
  await expect(page.getByText("Product Designer")).toBeVisible()
  await expect(page.getByText("Backend Developer")).toHaveCount(0)

  await search.fill("")
  await expect(page.getByText("Backend Developer")).toBeVisible()
})

test("editing work mode in the row persists through the API", async ({ page }) => {
  const row = page.getByRole("row").filter({ hasText: "Product Designer" })
  await row.getByRole("button", { name: /edit work mode/i }).click()
  await page.getByRole("option", { name: "On-site" }).click()

  await expect(page.getByText("Application updated")).toBeVisible()
  await expect(row.getByRole("button", { name: /edit work mode/i })).toHaveText("On-site")

  await page.reload()
  await expect(
    page
      .getByRole("row")
      .filter({ hasText: "Product Designer" })
      .getByRole("button", { name: /edit work mode/i }),
  ).toHaveText("On-site")
})

test("stage history dialog opens from the spreadsheet", async ({ page }) => {
  const row = page.getByRole("row").filter({ hasText: "Backend Developer" })
  await row.getByRole("button", { name: /change stage/i }).click()

  await expect(page.getByText("Technical interview booked")).toBeVisible()
  await expect(page.getByText("Recruiter call")).toBeVisible()
})
