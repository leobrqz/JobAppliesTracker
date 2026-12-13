import { expect, test } from "@playwright/test"

test("knowledge import is selective and editing controls resume access", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 740 })
  await page.goto("/knowledge")
  await page.locator("input[type=file]").setInputFiles({
    name: "facts.md",
    mimeType: "text/markdown",
    buffer: Buffer.from(
      "# Career\n- Automated 42 reports with Python.\n- Private example"
    ),
  })
  await expect(
    page.getByRole("button", { name: "Import selected" })
  ).toBeDisabled()
  await page.getByRole("checkbox", { name: /Automated/ }).check()
  await expect(page.getByLabel("Use in")).toHaveValue("private")
  await page.getByRole("button", { name: "Import selected" }).click()
  const row = page
    .getByRole("article")
    .filter({ hasText: "Automated 42 reports" })
  await expect(row).toContainText("Private")
  await expect(page.getByText("Private example")).toHaveCount(0)
  await row.getByLabel("Edit note").click()
  await page.getByLabel("Use in").selectOption("resume")
  await page.getByRole("button", { name: "Save note" }).click()
  await expect(row).toContainText("Chat & resumes")
  await page.reload()
  await expect(row).toContainText("Chat & resumes")
  await row.getByLabel("Delete note").click()
  await page.getByRole("button", { name: "Delete", exact: true }).click()
  await expect(row).toHaveCount(0)
})

test("assistant previews a change before approval and remembers the model", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 740 })
  await page.route("**/api/assistant/threads", (route) =>
    route.fulfill({
      json: { threads: [], providers: [{ id: "codex", model: "test" }] },
    })
  )
  await page.route("**/api/studio/models/codex", (route) =>
    route.fulfill({
      json: {
        defaultModel: "abc",
        models: [
          {
            id: "abc",
            name: "ABC",
            efforts: ["low", "high"],
            defaultEffort: "high",
          },
        ],
      },
    })
  )
  const turn = {
    question: "Add Rust",
    answer: "Please review",
    state: "pending",
    id: 5,
    thread: "test",
    provider: "codex",
    model: "abc",
    proposal: { action: "skill", values: { name: "Rust", group: "Languages" } },
  }
  let applies = 0
  await page.route("**/api/assistant/ask", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      question: "Add Rust",
      provider: "codex",
      model: "abc",
      effort: "low",
    })
    return route.fulfill({ json: turn })
  })
  await page.route("**/api/assistant/turns/5/apply", (route) => {
    applies++
    return route.fulfill({ json: { ...turn, state: "applied" } })
  })
  await page.goto("/assistant")
  await page.getByRole("button", { name: "Choose model", exact: true }).click()
  await page.getByLabel("Effort").selectOption("low")
  await page.getByRole("button", { name: "Use model" }).click()
  await page.getByRole("textbox", { name: "Message" }).fill("Add Rust")
  await page.getByRole("button", { name: "Send message" }).click()
  await expect(page.getByText("Languages")).toBeVisible()
  expect(applies).toBe(0)
  await page.getByRole("button", { name: "Apply", exact: true }).click()
  await expect(page.getByText("Applied · View")).toBeVisible()
  expect(applies).toBe(1)
  expect(
    await page
      .locator("#content")
      .evaluate((e) => e.scrollWidth <= e.clientWidth)
  ).toBeTruthy()
  await page.reload()
  await expect(page.getByText("Codex · abc · low")).toBeVisible()
})

test("compares selected resumes and revises a specific draft before saving", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 780 })
  const resumes = [
    { id: 12, name: "Data.pdf" },
    { id: 15, name: "Analyst.docx" },
    { id: 19, name: "Marketing.pdf" },
  ]
  await page.addInitScript(() =>
    localStorage.setItem(
      "assistant.choice",
      JSON.stringify({ provider: "codex", model: "test" })
    )
  )
  await page.route("**/api/assistant/threads", (r) =>
    r.fulfill({
      json: {
        resumes,
        threads: [],
        providers: [{ id: "codex", model: "test" }],
      },
    })
  )
  let count = 0
  const draft = {
    question: "Rewrite this",
    answer: "Done",
    thread: "draft-thread",
    provider: "codex",
    model: "test",
    state: "pending",
    proposal: {
      action: "draft_resume",
      values: {
        name: "New resume",
        cv: "Ana Example\nExperience\nBuilt SQL reports.",
      },
    },
  }
  await page.route("**/api/assistant/ask", (r) => {
    count++
    expect(r.request().postDataJSON().resume_ids).toEqual([12, 15])
    if (count === 2) expect(r.request().postDataJSON().draft_id).toBe(1)
    return r.fulfill({ json: { ...draft, id: count } })
  })
  await page.route("**/api/assistant/turns/2/apply", (r) =>
    r.fulfill({
      json: {
        ...draft,
        id: 2,
        state: "applied",
        proposal: {
          ...draft.proposal,
          saved: { id: 20, name: "New resume.pdf" },
        },
      },
    })
  )
  await page.goto("/assistant?resume=12")
  await page.getByRole("button", { name: "Attach resume" }).click()
  await expect(page.getByLabel("Data.pdf")).toBeChecked()
  await page.getByLabel("Analyst.docx").check()
  await expect(page.getByLabel("Marketing.pdf")).toBeDisabled()
  await page.getByRole("button", { name: "Done" }).click()
  const input = page.getByRole("textbox", { name: "Message" })
  await input.fill("Rewrite this")
  await input.press("Enter")
  await page.getByRole("button", { name: "Request changes" }).click()
  await expect(page.getByText("Editing New resume")).toBeVisible()
  await input.fill("Shorten it")
  await input.press("Enter")
  const save = page.getByRole("button", { name: "Save to profile" })
  await expect(save).toHaveCount(2)
  await save.last().click()
  await expect(
    page.getByRole("link", { name: "Open in studio" })
  ).toHaveAttribute("href", "/studio?resume=20")
  await expect(page.getByRole("button", { name: "Download PDF" })).toBeVisible()
  expect(
    await page.locator("main").evaluate((e) => e.scrollWidth - e.clientWidth)
  ).toBe(0)
})
