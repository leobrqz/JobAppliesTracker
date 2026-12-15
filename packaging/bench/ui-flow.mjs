#!/usr/bin/env node
// Headless Chromium driver for the portable benchmark harness.
// Speaks JSON lines on stdin/stdout so the Python harness can sample the
// browser process tree separately from the app tree and time flows precisely.
import path from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"
import fs from "node:fs"

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, "..", "..")
const PLAYWRIGHT_ENTRY = pathToFileURL(
  path.join(ROOT, "frontend", "node_modules", "playwright", "index.mjs"),
).href
const { chromium } = await import(PLAYWRIGHT_ENTRY)

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
let browser = null
let context = null
let page = null
let tracker = { requests: [], allRequests: [], pending: 0, lastActivity: Date.now(), consoleErrors: [], pageErrors: [], failed: [], httpErrors: [] }

function send(payload) {
  process.stdout.write(JSON.stringify(payload) + "\n")
}

function resetTracker() {
  tracker = { requests: [], allRequests: [], pending: 0, lastActivity: Date.now(), consoleErrors: [], pageErrors: [], failed: [], httpErrors: [] }
}

function attachPage(pageObj) {
  pageObj.on("request", (req) => {
    const url = req.url()
    try {
      const parsed = new URL(url)
      tracker.allRequests.push({ method: req.method(), path: parsed.pathname + parsed.search, type: req.resourceType(), at: Date.now() })
    } catch {}
    if (url.includes("/api/")) {
      tracker.pending += 1
      tracker.lastActivity = Date.now()
      tracker.requests.push({ method: req.method(), url, path: new URL(url).pathname + new URL(url).search })
    }
  })
  const done = (req) => {
    const url = req.url()
    if (url.includes("/api/")) {
      tracker.pending = Math.max(0, tracker.pending - 1)
      tracker.lastActivity = Date.now()
    }
  }
  pageObj.on("requestfinished", done)
  pageObj.on("requestfailed", (req) => {
    done(req)
    if (req.url().includes("/api/")) tracker.failed.push(req.url())
  })
  pageObj.on("response", (res) => {
    if (res.status() >= 400) {
      if (res.url().includes("/api/")) tracker.failed.push(`${res.status()} ${res.url()}`)
      else tracker.httpErrors.push(`${res.status()} ${res.url()}`)
    }
  })
  pageObj.on("console", (msg) => {
    if (msg.type() === "error") tracker.consoleErrors.push(msg.text())
  })
  pageObj.on("pageerror", (err) => tracker.pageErrors.push(String(err && err.message ? err.message : err)))
}

async function waitQuiet(quietMs = 120, timeout = 30000) {
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    if (tracker.pending === 0 && Date.now() - tracker.lastActivity >= quietMs) return true
    await sleep(15)
  }
  return false
}

async function waitRoute(route, { heading, extra, text } = {}) {
  const selector = `main .page[data-route="${route}"]`
  await page.locator(selector).waitFor({ state: "visible", timeout: 30000 })
  if (heading) {
    await page.getByRole("heading", { name: heading, exact: true }).first().waitFor({ state: "visible", timeout: 30000 })
  }
  if (text) {
    await page.getByText(text, { exact: false }).first().waitFor({ state: "visible", timeout: 30000 })
  }
  await page.waitForFunction(
    () => document.fonts.status === "loaded" && document.querySelectorAll(".animate-pulse").length === 0,
    null,
    { timeout: 30000 },
  )
  if (extra === "dashboard") {
    await page.waitForFunction(
      () => {
        const main = document.querySelector("main")
        if (!main) return false
        const text = main.innerText
        return text.includes("Response rate") && !text.includes("Could not load")
      },
      null,
      { timeout: 30000 },
    )
  } else if (extra === "applications") {
    await page.waitForFunction(
      () => {
        const main = document.querySelector("main")
        if (!main) return false
        const text = main.innerText
        return text.includes("Applications") && (text.includes("No applications") || main.querySelector("table tbody tr") !== null)
      },
      null,
      { timeout: 30000 },
    )
  }
  await waitQuiet(120)
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
}

async function openContext({ viewport = { width: 1280, height: 900 }, theme, colorScheme } = {}) {
  if (context) {
    await context.close().catch(() => {})
  }
  context = await browser.newContext({
    viewport,
    deviceScaleFactor: 1,
    locale: "en-US",
    timezoneId: "UTC",
    colorScheme: colorScheme ?? "light",
    reducedMotion: "reduce",
  })
  if (theme) {
    await context.addInitScript((value) => {
      try {
        localStorage.setItem("theme", value)
      } catch {}
    }, theme)
  }
  page = await context.newPage()
  resetTracker()
  attachPage(page)
}

function summaryRequests() {
  const counts = {}
  for (const item of tracker.requests) {
    const key = `${item.method} ${item.path.split("?")[0]}`
    counts[key] = (counts[key] || 0) + 1
  }
  return counts
}

function navMetrics() {
  return page.evaluate(() => {
    const nav = performance.getEntriesByType("navigation")[0]
    const paints = performance.getEntriesByType("paint")
    return {
      dom_content_loaded_ms: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
      load_event_ms: nav ? Math.round(nav.loadEventEnd) : null,
      first_paint_ms: paints.find((p) => p.name === "first-paint")?.startTime ?? null,
      first_contentful_paint_ms: paints.find((p) => p.name === "first-contentful-paint")?.startTime ?? null,
      js_heap_bytes: performance.memory ? performance.memory.usedJSHeapSize : null,
      resources: performance.getEntriesByType("resource").length,
    }
  })
}

async function handle(cmd) {
  switch (cmd.cmd) {
    case "init": {
      browser = await chromium.launch({
        headless: true,
        args: ["--disable-gpu", "--disable-background-networking", "--disable-component-update", "--disable-sync", "--no-first-run"],
      })
      send({ ok: true, event: "ready", pid: process.pid })
      return true
    }
    case "open": {
      await openContext({ theme: cmd.theme })
      const started = Date.now()
      const response = await page.goto(cmd.url, { waitUntil: "domcontentloaded", timeout: 45000 })
      const status = response ? response.status() : null
      await waitRoute(cmd.route, { heading: cmd.heading, extra: cmd.extra, text: cmd.text })
      const elapsed = Date.now() - started
      const metrics = await navMetrics()
      send({
        ok: true,
        status,
        duration_ms: elapsed,
        nav: metrics,
        api_requests: tracker.requests.length,
        api_counts: summaryRequests(),
        failed: tracker.failed.slice(),
        http_errors: tracker.httpErrors.slice(),
        console_errors: tracker.consoleErrors.slice(),
        page_errors: tracker.pageErrors.slice(),
      })
      return true
    }
    case "navigate": {
      const before = tracker.requests.length
      const beforeResources = await page.evaluate(() => performance.getEntriesByType("resource").length)
      let linkLocator = null
      if (cmd.link) {
        linkLocator = page.locator('nav[aria-label="Main"]').getByRole("link", { name: cmd.link, exact: true }).first()
      }
      if (cmd.waitMsBeforeClick) await sleep(cmd.waitMsBeforeClick)
      if (linkLocator && cmd.hoverMs) {
        await linkLocator.hover()
        await sleep(cmd.hoverMs)
      }
      const started = Date.now()
      if (linkLocator) {
        await linkLocator.click()
      } else if (cmd.button) {
        await page.getByRole("button", { name: cmd.button, exact: true }).first().click()
      }
      await waitRoute(cmd.route, { heading: cmd.heading, extra: cmd.extra, text: cmd.text })
      const elapsed = Date.now() - started
      const newResources = await page.evaluate((startIndex) => performance.getEntriesByType("resource").slice(startIndex).map((entry) => ({
        name: entry.name.replace(location.origin, ""),
        duration_ms: Math.round(entry.duration),
        transfer_bytes: entry.transferSize || 0,
        decoded_bytes: entry.decodedBodySize || 0,
      })), beforeResources).catch(() => [])
      send({
        ok: true,
        duration_ms: elapsed,
        api_requests: tracker.requests.length - before,
        api_counts: summaryRequests(),
        new_resources: newResources,
        expect_text_found: cmd.expectText ? (await page.locator("body").innerText()).includes(cmd.expectText) : null,
        failed: tracker.failed.slice(),
        console_errors: tracker.consoleErrors.slice(),
        page_errors: tracker.pageErrors.slice(),
      })
      return true
    }
    case "goto": {
      const started = Date.now()
      const response = await page.goto(cmd.url, { waitUntil: "domcontentloaded", timeout: 45000 })
      await waitRoute(cmd.route, { heading: cmd.heading, extra: cmd.extra, text: cmd.text })
      const elapsed = Date.now() - started
      send({
        ok: true,
        status: response ? response.status() : null,
        duration_ms: elapsed,
        nav: await navMetrics(),
        api_counts: summaryRequests(),
        failed: tracker.failed.slice(),
        console_errors: tracker.consoleErrors.slice(),
        page_errors: tracker.pageErrors.slice(),
      })
      return true
    }
    case "preload": {
      await page.evaluate(({ chunks, mode }) => {
        for (const href of chunks) {
          const existing = document.querySelector(`link[data-jt-preload="${href}"]`)
          if (existing) continue
          const link = document.createElement("link")
          link.rel = mode || "prefetch"
          link.as = "script"
          link.href = href
          link.setAttribute("data-jt-preload", href)
          document.head.appendChild(link)
        }
      }, cmd)
      await sleep(cmd.waitMs ?? 200)
      send({ ok: true })
      return true
    }
    case "pageinfo": {
      const info = await page.evaluate(() => ({
        href: location.href,
        main_text: (document.querySelector("main")?.innerText || "").slice(0, 2000),
        preload_links: [...document.querySelectorAll("link[data-jt-preload]")].map((el) => el.getAttribute("href")),
        preload_rel: [...document.querySelectorAll("link[data-jt-preload]")].map((el) => el.rel),
        session_preload: (() => { try { return localStorage.getItem("jat.route-preload.v1") } catch { return null } })(),
        session_preload_v1: (() => { try { return sessionStorage.getItem("jat.route-preload.v1") } catch { return null } })(),
        resources: performance.getEntriesByType("resource").map((entry) => ({
          name: entry.name.replace(location.origin, ""),
          initiatorType: entry.initiatorType,
          duration_ms: Math.round(entry.duration),
          transfer_bytes: entry.transferSize || 0,
          decoded_bytes: entry.decodedBodySize || 0,
        })),
      }))
      send({ ok: true, ...info, all_requests: tracker.allRequests.slice() })
      return true
    }
    case "requests": {
      send({ ok: true, all_requests: tracker.allRequests.slice(), api_requests: tracker.requests.slice() })
      return true
    }
    case "filter": {
      const input = page.locator(cmd.selector ?? "#applications-search")
      await input.waitFor({ state: "visible", timeout: 15000 })
      const before = tracker.requests.length
      const started = Date.now()
      const trimmed = (cmd.text ?? "").trim()
      const responsePromise = page.waitForResponse((res) => {
        const u = new URL(res.url())
        if (u.pathname !== "/api/applications/" && u.pathname !== "/api/applications/summary") return false
        if (!u.search) return false
        if (trimmed) return u.searchParams.get("q") === trimmed
        return !u.searchParams.has("q")
      }, { timeout: 20000 }).catch(() => null)
      await input.fill(cmd.text)
      await responsePromise
      await page.waitForFunction(
        () => document.querySelectorAll(".animate-pulse").length === 0,
        null,
        { timeout: 20000 },
      )
      await waitQuiet(120, 30000)
      const elapsed = Date.now() - started
      const text = await page.locator("main").innerText()
      send({
        ok: true,
        duration_ms: elapsed,
        api_requests: tracker.requests.length - before,
        api_counts: summaryRequests(),
        row_text_sample: text.slice(0, 300),
        failed: tracker.failed.slice(),
        http_errors: tracker.httpErrors.slice(),
        console_errors: tracker.consoleErrors.slice(),
        page_errors: tracker.pageErrors.slice(),
      })
      return true
    }
    case "saveApplication": {
      await page.getByRole("button", { name: cmd.openButton ?? "New Application", exact: true }).first().click()
      const dialog = page.getByRole("dialog")
      await dialog.waitFor({ state: "visible", timeout: 15000 })
      const title = cmd.title ?? "Benchmark Role"
      await dialog.locator("#job_title").fill(title)
      const companyInput = dialog.locator("#company-input")
      if (await companyInput.count()) await companyInput.fill(cmd.company ?? "Benchmark Co")
      // Select platform if a placeholder is shown.
      const platformTrigger = dialog.getByRole("combobox").first()
      const platformText = await platformTrigger.innerText().catch(() => "")
      if (/select platform/i.test(platformText) || !platformText.trim()) {
        await platformTrigger.click()
        await page.getByRole("option").first().click()
      }
      const started = Date.now()
      const before = tracker.requests.length
      await dialog.getByRole("button", { name: cmd.submitButton ?? "Create Application", exact: true }).click()
      await dialog.waitFor({ state: "hidden", timeout: 20000 })
      await waitQuiet(200, 30000)
      const elapsed = Date.now() - started
      const bodyText = await page.locator("main").innerText()
      send({
        ok: true,
        duration_ms: elapsed,
        api_requests: tracker.requests.length - before,
        api_counts: summaryRequests(),
        created_visible: bodyText.includes(title),
        failed: tracker.failed.slice(),
        console_errors: tracker.consoleErrors.slice(),
        page_errors: tracker.pageErrors.slice(),
      })
      return true
    }
    case "stats": {
      send({ ok: true, api_counts: summaryRequests(), tracker_state: { pending: tracker.pending, failed: tracker.failed, http_errors: tracker.httpErrors, console_errors: tracker.consoleErrors, page_errors: tracker.pageErrors } })
      return true
    }
    case "screenshot": {
      await openContext({ viewport: cmd.viewport ?? { width: 1280, height: 900 }, theme: cmd.theme, colorScheme: cmd.theme })
      await page.goto(cmd.url, { waitUntil: "domcontentloaded", timeout: 45000 })
      await waitRoute(cmd.route, { heading: cmd.heading, extra: cmd.extra, text: cmd.text })
      await page.addStyleTag({
        content: "*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}html{scrollbar-width:none!important}::-webkit-scrollbar{display:none!important}[data-sonner-toaster],[data-sonner-toast]{display:none!important;visibility:hidden!important}",
      }).catch(() => {})
      // Wait for images (e.g. remote/slow platform icons) to finish loading or fail.
      await page.evaluate(() => Promise.race([
        Promise.all(Array.from(document.images).map((img) => img.complete ? Promise.resolve() : new Promise((resolve) => {
          img.addEventListener("load", resolve, { once: true })
          img.addEventListener("error", resolve, { once: true })
        }))),
        new Promise((resolve) => setTimeout(resolve, 2000)),
      ])).catch(() => {})
      // Let background reminders settle, then hide any toast and reset scroll.
      await sleep(350)
      await page.evaluate(() => {
        document.querySelectorAll("[data-sonner-toaster]").forEach((el) => el.remove())
        window.scrollTo(0, 0)
      })
      await sleep(cmd.settleMs ?? 300)
      await page.screenshot({ path: cmd.path, fullPage: !!cmd.fullPage, animations: "disabled" })
      send({ ok: true, path: cmd.path, url: page.url(), console_errors: tracker.consoleErrors.slice(), page_errors: tracker.pageErrors.slice(), failed: tracker.failed.slice() })
      return true
    }
    case "close": {
      if (browser) await browser.close().catch(() => {})
      send({ ok: true })
      return false
    }
    default:
      send({ ok: false, error: "unknown command " + cmd.cmd })
      return true
  }
}

let buffer = ""
process.stdin.setEncoding("utf8")
process.stdin.on("data", async (chunk) => {
  buffer += chunk
  let index
  while ((index = buffer.indexOf("\n")) >= 0) {
    const line = buffer.slice(0, index).trim()
    buffer = buffer.slice(index + 1)
    if (!line) continue
    try {
      const cmd = JSON.parse(line)
      const keepGoing = await handle(cmd)
      if (!keepGoing) {
        process.exit(0)
      }
    } catch (error) {
      send({ ok: false, error: String(error && error.stack ? error.stack : error) })
    }
  }
})
process.stdin.on("end", () => process.exit(0))
