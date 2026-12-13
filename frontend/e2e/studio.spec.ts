import { test, expect } from "@playwright/test"

const cv =
  "Ana Souza\nana@example.org\nExperiência\nAnalista · 2022 – 2026\n• Reduzi o tempo de análise em 35% com SQL.\nCompetências\nExcel, SQL"
const job = "Requisitos: SQL, Python e Excel. Diferenciais: Power BI."

test.beforeEach(async ({ page }) => {
  await page.route("**/api/studio/models/*", (route) =>
    route.fulfill({
      json: {
        defaultModel: "astra",
        models: [
          {
            id: "astra",
            name: "Astra",
            images: true,
            efforts: ["low", "high", "ultra"],
            defaultEffort: "high",
          },
          {
            id: "luna",
            name: "Luna",
            images: true,
            efforts: ["low", "medium", "max"],
            defaultEffort: "medium",
          },
          {
            id: "text",
            name: "Text only",
            images: false,
            efforts: [],
            defaultEffort: null,
          },
        ],
      },
    })
  )
})

test("reviews a model proposal separately from the resume and undoes it", async ({
  page,
}) => {
  await page.route("**/api/studio/review", async (route) => {
    const response = await route.fetch()
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        providers: [
          { id: "codex", model: "ChatGPT login" },
          { id: "openai", model: "test-gpt" },
          { id: "anthropic", model: "test-claude" },
        ],
      },
    })
  })
  const revised = cv.replace(
    "Reduzi o tempo de análise em 35% com SQL.",
    "Com SQL, reduzi em 35% o tempo de análise."
  )
  const sent: string[] = []
  const used: number[][] = []
  await page.route("**/api/studio/context", (route) =>
    route.fulfill({
      json: [
        {
          id: 4,
          version: 1,
          text: "Automatizei testes em Python.",
          kind: "achievement",
          scope: "resume",
        },
      ],
    })
  )
  let remembered = ""
  await page.route("**/api/assistant/notes", (route) => {
    const body = route.request().postDataJSON()
    remembered = body.text
    return route.fulfill({ json: { ...body, id: 8, version: 1 } })
  })
  await page.route("**/api/studio/rewrite", (route) => {
    expect(route.request().postDataJSON().instructions).toBe("Lead with SQL.")
    if (sent.length === 2)
      expect(route.request().postDataJSON().cv).toBe(revised)
    const { provider, model, effort, notes } = route.request().postDataJSON()
    used.push(notes.map((n: { id: number }) => n.id))
    sent.push([provider, model, effort].join("/"))
    return route.fulfill({
      json: {
        draft: revised,
        memory: "Reduzi o tempo de análise em 35% com SQL.",
        assessment: "A redução de tempo mostra impacto.",
        question: "Quem usava a análise?",
        alternative: "Verifique se a mudança antecipou o fechamento.",
      },
    })
  })
  await page.goto("/studio")
  await page.getByLabel("Job description").fill(job)
  await page.getByLabel("Resume text").fill(cv)
  await page.getByText("Analyze resume").click()
  await page.getByText("How scoring works").click()
  await expect(page.getByText(/inspired by CvPorVaga/)).toBeVisible()
  await page.getByRole("button", { name: "Excel", exact: true }).click()
  await expect(
    page.getByLabel("What did you change using Excel?")
  ).toBeVisible()
  await page.getByRole("button", { name: "Tailor resume" }).click()
  const editor = page.getByRole("textbox", { name: "Draft" })
  const original = await editor.inputValue()
  const review = page.getByRole("button", { name: "Review & rewrite" })
  await review.click()
  expect(sent).toEqual([])
  await page.getByLabel("Requested changes").fill("Lead with SQL.")
  await page.getByText(/Knowledge · 1 of 1/).click()
  await page.getByRole("checkbox", { name: /Automatizei testes/ }).uncheck()
  await page.getByRole("button", { name: "Anthropic", exact: true }).click()
  await page.getByRole("button", { name: /Send to Anthropic/ }).click()
  await expect(page.getByText("Quem usava a análise?")).toBeVisible()
  await expect(page.getByLabel("Proposed resume")).toHaveValue(revised)
  await page.getByRole("button", { name: "Save to knowledge" }).click()
  await expect(
    page.getByRole("button", { name: "Save to knowledge" })
  ).toHaveCount(0)
  expect(remembered).toContain("35%")
  await page.getByRole("button", { name: "Keep current" }).click()
  await expect(editor).toHaveValue(original)
  await review.click()
  await page.getByRole("button", { name: "Codex", exact: true }).click()
  const model = page.getByRole("combobox", { name: "Model", exact: true })
  const effort = page.getByRole("combobox", { name: "Effort", exact: true })
  await expect(effort).toHaveValue("high")
  await effort.selectOption("ultra")
  await model.selectOption("luna")
  await expect(effort).toHaveValue("medium")
  await expect(effort.locator("option[value=ultra]")).toHaveCount(0)
  await effort.selectOption("max")
  await page.getByRole("button", { name: /Send to Codex/ }).click()
  await expect(page.getByText("Quem usava a análise?")).toBeVisible()
  await page.getByRole("button", { name: "Request changes" }).click()
  await page.getByLabel("Changes to the proposed resume").fill("Lead with SQL.")
  await expect(model).toHaveValue("luna")
  await expect(effort).toHaveValue("max")
  await page.getByRole("button", { name: "OpenAI", exact: true }).click()
  await page.getByRole("button", { name: /Send to OpenAI/ }).click()
  await page.getByRole("button", { name: "Apply rewrite" }).click()
  expect(sent).toEqual([
    "anthropic/astra/high",
    "codex/luna/max",
    "openai/astra/high",
  ])
  await expect(editor).toHaveValue(revised)
  expect(used).toEqual([[], [4], [4]])
  await page.getByRole("button", { name: "Undo change" }).click()
  await expect(editor).toHaveValue(original)
})

test("scans require a deliberate provider choice and offer setup without keys", async ({
  page,
}) => {
  let setup = true
  const actions: string[] = []
  await page.route("**/api/studio/import*", (route) => {
    const provider = new URL(route.request().url()).searchParams.get("provider")
    const params = new URL(route.request().url()).searchParams
    if (provider)
      actions.push(
        [provider, params.get("model"), params.get("effort")].join("/")
      )
    return route.fulfill({
      json: provider
        ? { scanned: true, text: cv }
        : {
            scanPages: 1,
            providers: setup ? [] : [{ id: "openai", model: "test-gpt" }],
          },
    })
  })
  await page.goto("/studio")
  await expect(page.getByLabel("Resume text")).toBeEnabled()
  const file = {
    name: "resume.png",
    mimeType: "image/png",
    buffer: Buffer.from("test"),
  }
  await page.getByLabel("Upload resume").setInputFiles(file)
  await expect(page.getByText("OPENAI_API_KEY")).toBeVisible()
  await page.getByText("Close setup").click()
  setup = false
  await page.getByLabel("Upload resume").setInputFiles(file)
  await expect(page.getByText(/one scanned page/)).toBeVisible()
  await page
    .getByRole("combobox", { name: "Model", exact: true })
    .selectOption("luna")
  await expect(page.getByRole("option", { name: "Text only" })).toHaveCount(0)
  await page
    .getByRole("combobox", { name: "Effort", exact: true })
    .selectOption("low")
  expect(actions).toEqual([])
  await page.getByRole("button", { name: /Send to OpenAI/ }).click()
  await expect(page.getByLabel("Resume text")).toHaveValue(cv)
  expect(actions).toEqual(["openai/luna/low"])
})

test("ranks saved jobs by coverage and opens the selected posting", async ({
  page,
  request,
}) => {
  const base = "http://localhost:8000/api/applications/"
  const [example] = await (await request.get(base)).json()
  const ids: number[] = []
  try {
    for (const [role, description] of [
      ["Cloud engineer", "Required: Kubernetes and Docker"],
      ["BI analyst", "Required: SQL and Excel"],
    ]) {
      const response = await request.post(base, {
        data: {
          job_title: role,
          job_description: description,
          status: "saved",
          platform_id: example.platform_id,
          current_stage: "application",
          applied_at: "2026-12-01",
        },
      })
      expect(response.ok()).toBeTruthy()
      ids.push((await response.json()).id)
    }
    await page.goto("/studio")
    await page.getByLabel("Resume text").fill(cv)
    await page.getByText("Compare saved jobs").click()
    const matches = page.locator(".match")
    await expect(matches.first()).toContainText("BI analyst")
    await expect(matches.first()).toContainText("100%")
    await matches.first().click()
    await expect(page.getByLabel("Job description")).toHaveValue(
      "Required: SQL and Excel"
    )
  } finally {
    for (const id of ids) await request.delete(base + id)
  }
})

test("tailors and rescans a resume without adding missing skills", async ({
  page,
}) => {
  await page.goto("/studio")
  await page.getByLabel("Job description").fill(job)
  await page.getByLabel("Resume text").fill(cv)
  await page.getByText("Analyze resume").click()
  await expect(page.getByText("Keywords · 60%")).toBeVisible()
  await page.getByRole("button", { name: "SQL", exact: true }).click()
  await expect(page.locator(".evidence").getByText(/Reduzi/)).toBeVisible()
  await page.getByRole("button", { name: "Tailor resume" }).click()
  const editor = page.getByRole("textbox", { name: "Draft" })
  await expect(editor).not.toHaveValue(/Python/)
  await page.getByRole("button", { name: "Python", exact: true }).click()
  await page
    .getByPlaceholder("Describe your contribution and its result")
    .fill("Automatizei 5 relatórios com Python.")
  await page.getByText("Add to draft").click()
  await expect(editor).toHaveValue(/5 relatórios com Python/)
  await expect(page.getByText("Keywords · 90%")).toBeVisible()
  await page.getByRole("button", { name: "Edit", exact: true }).click()
  await page.getByRole("button", { name: "Remove Power BI" }).click()
  await page.getByText("Recalculate both scores").click()
  await expect(page.getByText("Keywords · 100%")).toBeVisible()
  await page.getByRole("button", { name: "Original", exact: true }).click()
  await expect(page.getByRole("textbox", { name: "Original" })).toHaveValue(cv)
  await expect(page.getByText("Keywords · 67%")).toBeVisible()
  await page.getByRole("button", { name: "Draft", exact: true }).click()
  await page.getByRole("button", { name: "Preview PDF" }).click()
  await expect(page.getByTitle("PDF preview")).toBeVisible()
  await page.getByRole("button", { name: "Close", exact: true }).click()
  await expect(page.getByRole("dialog")).not.toBeVisible()
  for (const format of ["pdf", "docx"]) {
    await page.getByLabel("Export format").selectOption(format)
    const download = page.waitForEvent("download")
    await page.getByRole("button", { name: "Download" }).click()
    const file = await download
    expect(file.suggestedFilename()).toBe("Resume." + format)
    expect(await file.failure()).toBeNull()
  }
  await page.getByText("Save to profile").click()
  await page.getByRole("button", { name: "Save version" }).click()
  await expect(page.getByText("Saved to Profile")).toBeVisible()
  await page.goto("/studio")
  await page.getByLabel("Saved resumes").selectOption({ label: "Resume.docx" })
  await expect(page.getByLabel("Resume text")).toHaveValue(/Python/)
})

test("mobile job selection attaches a letter to the selected application", async ({
  page,
  request,
}) => {
  const jobs = await (
    await request.get("http://localhost:8000/api/applications/")
  ).json()
  const app = jobs.find(
    (j: { job_title: string }) => j.job_title === "Backend Developer"
  )
  await page.setViewportSize({ width: 360, height: 795 })
  await page.goto("/studio?job=" + app.id)
  await expect(page.getByLabel("Role", { exact: true })).toHaveValue(
    "Backend Developer"
  )
  await page.getByLabel("Job description").fill(job)
  await page.getByLabel("Resume text").fill(cv)
  await page.getByText("Analyze resume").click()
  await page.getByRole("button", { name: "Cover letter" }).click()
  await expect(page.getByRole("textbox", { name: "Cover letter" })).toHaveValue(
    /Backend Developer/
  )
  await page.getByText("Attach to job").click()
  await expect(page.getByText("Attached to application")).toBeVisible()
  const docs = await (
    await request.get(
      "http://localhost:8000/api/applications/" + app.id + "/documents"
    )
  ).json()
  expect(
    docs.some(
      (d: { document_type: string }) => d.document_type === "cover_letter"
    )
  ).toBeTruthy()
  expect(
    await page.locator("main").evaluate((e) => e.scrollWidth - e.clientWidth)
  ).toEqual(0)
  await page.getByRole("button", { name: "Draft", exact: true }).click()
  await page.getByText("Save to profile").click()
  await expect(page.getByLabel("Link to job")).toHaveValue("0")
  await page.getByLabel("Link to job").selectOption(String(app.id))
  await page.getByRole("button", { name: "Save & link" }).click()
  await expect(page.getByText(/Linked to Backend Developer/)).toBeVisible()
  const updated = await (
    await request.get("http://localhost:8000/api/applications/" + app.id)
  ).json()
  expect(updated.resume_id).toBeGreaterThan(0)
  expect(updated.status).toBe(app.status)
})
