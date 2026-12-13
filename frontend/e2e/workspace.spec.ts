import { expect, test } from "@playwright/test"

test("sidebar preference survives reload and quick find opens a new application", async ({
  page,
}) => {
  await page.goto("/dashboard")
  await page.getByRole("button", { name: "Collapse sidebar" }).click()
  await expect(
    page.getByRole("button", { name: "Expand sidebar" })
  ).toBeVisible()
  await page.reload()
  await expect(
    page.getByRole("button", { name: "Expand sidebar" })
  ).toBeVisible()
  await page.keyboard.press("Control+k")
  const search = page.getByPlaceholder("Find a page or action…")
  await search.fill("New application")
  await search.press("Enter")
  await expect(
    page.getByRole("dialog", { name: "New Application" })
  ).toBeVisible()
  await page.keyboard.press("Escape")
  await page.getByRole("button", { name: "Filters" }).click()
  await expect(page.getByRole("combobox", { name: "Stage" })).toBeVisible()
})

test("profile details are saved together and accessible from mobile navigation", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 760 })
  await page.goto("/applications")
  await page.getByRole("button", { name: "Open navigation" }).click()
  await page.getByRole("link", { name: "Profile", exact: true }).click()
  await page.getByRole("button", { name: "Edit profile" }).click()
  await page.getByLabel("Full Name", { exact: true }).fill("Taylor Example")
  await page.getByLabel("Email", { exact: true }).fill("taylor@example.com")
  await page.getByRole("button", { name: "Save changes" }).click()
  await expect(
    page.getByRole("heading", { name: "Taylor Example" })
  ).toBeVisible()
  await page.reload()
  await expect(
    page.getByText("taylor@example.com", { exact: true })
  ).toBeVisible()
  await expect(page.getByRole("progressbar")).toHaveAttribute("value", "2")
  await page.getByRole("button", { name: "Hide profile progress" }).click()
  await page.reload()
  await expect(
    page.getByRole("heading", { name: "Taylor Example" })
  ).toBeVisible()
  await expect(page.getByRole("progressbar")).toHaveCount(0)
  await expect(
    page.locator(".profile-cover").getByText("taylor@example.com")
  ).toBeVisible()
  await page.getByRole("button", { name: "Education", exact: true }).click()
  await expect(page.getByText("Certifications", { exact: true })).toBeVisible()
  await page.goto("/settings#profile-sections")
  const preference = page.getByRole("switch", {
    name: "Show progress on incomplete profiles",
  })
  await expect(preference).not.toBeChecked()
  await preference.click()
  await expect(preference).toBeChecked()
  await page.goto("/profile")
  await expect(page.getByRole("progressbar")).toHaveAttribute("value", "2")
})

test("create and edit a role using the compact form", async ({ page }) => {
  await page.goto("/applications")
  await page.getByRole("button", { name: "New Application" }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Job Title *").fill("QA Engineer")
  await dialog.getByRole("combobox", { name: "Platform" }).click()
  await page.getByRole("option", { name: "Direct", exact: true }).click()
  await dialog.getByText("Role details & compensation").click()
  await dialog.getByLabel("Seniority").fill("Senior")
  await dialog.getByRole("button", { name: "Create Application" }).click()
  await page
    .getByRole("button", { name: "Edit QA Engineer", exact: true })
    .click()
  await expect(dialog.getByLabel("Seniority")).toHaveValue("Senior")
  await dialog.getByLabel("Job Title *").fill("QA Lead")
  await dialog.getByRole("button", { name: "Save Changes" }).click()
  await expect(
    page.getByRole("button", { name: "QA Lead", exact: true })
  ).toBeVisible()
})

test("drag a role between stages and hide empty columns", async ({ page }) => {
  await page.goto("/applications")
  await page.getByRole("button", { name: "Board", exact: true }).click()
  const board = page.getByRole("region", { name: "Applications Kanban board" })
  const card = board
    .getByRole("listitem")
    .filter({ hasText: "Product Designer" })
  const target = board.getByRole("region", { name: "interview", exact: true })
  await card.dragTo(target)
  await expect(target.getByText("Product Designer")).toBeVisible()
  await page.getByLabel("Hide empty stages").check()
  await expect(
    board.getByRole("heading", { name: "screening", exact: true })
  ).toHaveCount(0)
  await page.reload()
  await expect(target.getByText("Product Designer")).toBeVisible()
})

test("progress excludes custom fields and disappears on completion", async ({
  page,
}) => {
  const labels = [
    "Full Name",
    "Email",
    "Phone",
    "LinkedIn",
    "GitHub",
    "Location",
  ]
  await page.route("**/api/profile-data/", (route) =>
    route.fulfill({
      json: labels.map((label, id) => ({
        id,
        label,
        value: "Example",
        type: "text",
      })),
    })
  )
  await page.goto("/profile")
  await expect(page.getByRole("progressbar")).toHaveAttribute("value", "5")
  labels.push("Portfolio")
  await page.reload()
  await expect(page.getByRole("heading", { name: "Example" })).toBeVisible()
  await expect(page.getByRole("progressbar")).toHaveCount(0)
})
