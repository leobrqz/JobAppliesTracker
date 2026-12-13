#!/usr/bin/env node
/**
 * One-command local development runner.
 *
 * Prepares the SQLite database (migrations + default platforms), starts the
 * FastAPI backend and the Next.js frontend, waits until both answer, and stops
 * exactly the two processes it started when you press Ctrl+C or when either
 * one exits unexpectedly.
 *
 * Usage (from the repository root): npm run dev
 * Optional environment variables: BACKEND_PORT (43822), FRONTEND_PORT (43821),
 * DATABASE_URL, STORAGE_DIR, CORS_ORIGINS, NEXT_PUBLIC_API_URL.
 */

import { spawn, spawnSync } from "node:child_process"
import { existsSync } from "node:fs"
import net from "node:net"
import path from "node:path"
import process from "node:process"
import readline from "node:readline"
import { fileURLToPath } from "node:url"

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..")
const BACKEND_DIR = path.join(ROOT, "backend")
const FRONTEND_DIR = path.join(ROOT, "frontend")
const WEB_DIR = path.join(FRONTEND_DIR, "apps", "web")
const NEXT_BIN = [
  path.join(FRONTEND_DIR, "node_modules", "next", "dist", "bin", "next"),
  path.join(WEB_DIR, "node_modules", "next", "dist", "bin", "next"),
].find((candidate) => existsSync(candidate))
const IS_WINDOWS = process.platform === "win32"
const HOST = "127.0.0.1"
const STARTUP_TIMEOUT_MS = positiveInt(process.env.DEV_STARTUP_TIMEOUT_MS, 180_000)

const children = []
let stopping = false
let stoppingPromise = null
let requestedExitCode = 0

function positiveInt(value, fallback) {
  const parsed = Number.parseInt(value ?? "", 10)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : fallback
}

function parsePort(name, fallback) {
  const raw = process.env[name]
  if (raw === undefined || raw.trim() === "") return fallback
  const port = Number(raw)
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error(`${name} must be a port between 1 and 65535 (received "${raw}")`)
  }
  return port
}

function childEnv(extra = {}) {
  const env = { ...process.env, PYTHONUNBUFFERED: "1", PYTHONIOENCODING: "utf-8", ...extra }
  for (const key of ["DATABASE_URL", "STORAGE_DIR", "CORS_ORIGINS", "NEXT_PUBLIC_API_URL"]) {
    if (typeof env[key] === "string" && env[key].trim() === "") delete env[key]
  }
  return env
}

function runSync(command, args, options = {}) {
  return spawnSync(command, args, {
    cwd: BACKEND_DIR,
    encoding: "utf8",
    windowsHide: true,
    maxBuffer: 10 * 1024 * 1024,
    ...options,
  })
}

function findPython() {
  const candidates = []
  if (process.env.PYTHON?.trim()) candidates.push(process.env.PYTHON.trim())
  candidates.push(
    IS_WINDOWS
      ? path.join(BACKEND_DIR, ".venv", "Scripts", "python.exe")
      : path.join(BACKEND_DIR, ".venv", "bin", "python"),
    "python3",
    "python",
  )

  const problems = []
  for (const candidate of candidates) {
    if (candidate.includes(path.sep) && !existsSync(candidate)) {
      problems.push(`${candidate} (not found)`)
      continue
    }
    const result = spawnSync(candidate, ["--version"], { encoding: "utf8", windowsHide: true })
    const output = `${result.stdout ?? ""} ${result.stderr ?? ""}`.trim()
    if (result.status !== 0) {
      problems.push(`${candidate} (${output || "not runnable"})`)
      continue
    }
    const match = output.match(/Python\s+(\d+)\.(\d+)/)
    if (!match || Number(match[1]) < 3 || (Number(match[1]) === 3 && Number(match[2]) < 11)) {
      problems.push(`${candidate} (${output}; Python 3.11+ required)`)
      continue
    }
    return { command: candidate, version: output }
  }

  throw new Error(
    [
      "No usable Python 3.11+ interpreter was found.",
      "Create the backend environment first:",
      "  cd backend",
      "  python -m venv .venv",
      "  Windows: .venv\\Scripts\\activate    macOS/Linux: source .venv/bin/activate",
      "  pip install -r requirements.txt",
      `Tried: ${problems.join(", ")}`,
    ].join("\n"),
  )
}

function checkBackendDependencies(python) {
  const required = ["alembic", "fastapi", "uvicorn", "sqlalchemy", "pydantic_settings", "multipart"]
  const code = `import ${required.join(", ")}`
  const result = runSync(python.command, ["-c", code], { env: childEnv() })
  if (result.status !== 0) {
    throw new Error(
      [
        `Backend dependencies are missing for ${python.command}.`,
        "Install them with:",
        "  cd backend",
        IS_WINDOWS ? "  .venv\\Scripts\\python -m pip install -r requirements.txt" : "  .venv/bin/python -m pip install -r requirements.txt",
        (result.stderr || result.stdout || "").trim(),
      ]
        .filter(Boolean)
        .join("\n"),
    )
  }
  if (!existsSync(path.join(BACKEND_DIR, "alembic.ini"))) {
    throw new Error("backend/alembic.ini is missing; run this command from a complete checkout.")
  }
}

function checkFrontendDependencies() {
  if (!NEXT_BIN || !existsSync(NEXT_BIN)) {
    throw new Error(
      [
        "Frontend dependencies are not installed (Next.js binary not found).",
        "Install them with:",
        "  cd frontend",
        "  pnpm install",
      ].join("\n"),
    )
  }

  const pnpm = spawnSync(IS_WINDOWS ? "where.exe" : "pnpm", IS_WINDOWS ? ["pnpm"] : ["--version"], {
    encoding: "utf8",
    windowsHide: true,
  })
  if (pnpm.status !== 0) {
    console.log("[dev] Warning: pnpm was not found on PATH, but the frontend dependencies are already installed.")
  }
}

function probeBackendConfig(python) {
  const code = [
    "import json",
    "from app.core.config import settings",
    "print(json.dumps({",
    "  'database': str(settings.sqlite_path) if settings.sqlite_path else settings.database_url,",
    "  'storage': str(settings.storage_path),",
    "  'cors': settings.cors_origins_list,",
    "}))",
  ].join("\n")
  const result = runSync(python.command, ["-c", code], { env: childEnv() })
  if (result.status !== 0) {
    throw new Error(`Invalid backend configuration:\n${(result.stderr || result.stdout || "").trim()}`)
  }
  const lastLine = result.stdout.trim().split(/\r?\n/).filter(Boolean).pop()
  try {
    return JSON.parse(lastLine)
  } catch {
    throw new Error(`Could not read backend configuration:\n${result.stdout.trim()}`)
  }
}

function prepareDatabase(python) {
  const result = runSync(python.command, ["-m", "app.cli", "init"], { env: childEnv() })
  if (result.status !== 0) {
    throw new Error(`Database preparation failed:\n${(result.stderr || result.stdout || "").trim()}`)
  }
  const lines = `${result.stdout ?? ""}\n${result.stderr ?? ""}`
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.startsWith("database:") || line.startsWith("seeded platforms:"))
  for (const line of lines) console.log(`[db] ${line}`)
}

function assertPortFree(port, label) {
  return new Promise((resolve, reject) => {
    const server = net.createServer()
    server.unref()
    server.once("error", (error) => {
      reject(
        new Error(
          `${label} port ${port} is already in use (${error.code ?? error.message}). ` +
            `Stop that process or set ${label === "Backend" ? "BACKEND_PORT" : "FRONTEND_PORT"} to a free port.`,
        ),
      )
    })
    server.listen({ host: HOST, port, exclusive: true }, () => server.close(resolve))
  })
}

function pipeLines(stream, name, target) {
  const reader = readline.createInterface({ input: stream, crlfDelay: Infinity })
  reader.on("line", (line) => target.write(`[${name}] ${line}\n`))
}

function startChild(name, command, args, options) {
  const child = spawn(command, args, {
    cwd: options.cwd,
    env: options.env,
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
    detached: !IS_WINDOWS,
    shell: false,
  })

  const record = { name, child, exited: false, code: null }
  record.exitPromise = new Promise((resolve) => {
    child.once("exit", (code, signal) => {
      record.exited = true
      record.code = code
      resolve(code ?? signal)
      if (!stopping) {
        console.error(`\n[dev] ${name} exited unexpectedly (${code ?? signal ?? "unknown"}).`)
        void shutdown(1)
      }
    })
  })

  child.once("error", (error) => {
    if (!stopping) {
      console.error(`\n[dev] Could not start ${name}: ${error.message}`)
      void shutdown(1)
    }
  })

  pipeLines(child.stdout, name, process.stdout)
  pipeLines(child.stderr, name, process.stderr)
  children.push(record)
  return record
}

function terminate(record, force) {
  const pid = record.child.pid
  if (!pid || record.exited) return
  if (IS_WINDOWS) {
    const args = ["/PID", String(pid), "/T"]
    if (force) args.push("/F")
    spawnSync("taskkill", args, { stdio: "ignore", windowsHide: true })
    return
  }
  try {
    process.kill(-pid, force ? "SIGKILL" : "SIGTERM")
  } catch {
    try {
      record.child.kill(force ? "SIGKILL" : "SIGTERM")
    } catch {
      // The process already exited.
    }
  }
}

function waitForExit(record, timeoutMs) {
  return Promise.race([
    record.exitPromise.then(() => true),
    new Promise((resolve) => setTimeout(() => resolve(false), timeoutMs)),
  ])
}

async function stopChild(record) {
  if (record.exited) return
  terminate(record, false)
  if (await waitForExit(record, 1_500)) {
    console.log(`[dev] ${record.name} stopped.`)
    return
  }
  terminate(record, true)
  await waitForExit(record, 3_000)
  console.log(`[dev] ${record.name} stopped (forced).`)
}

function shutdown(code = 0) {
  if (code > 0) requestedExitCode = code
  if (stoppingPromise) return stoppingPromise
  stopping = true
  console.log("\n[dev] Stopping backend and frontend...")
  stoppingPromise = (async () => {
    await Promise.all(children.map((record) => stopChild(record)))
    console.log("[dev] Stopped.")
    process.exit(requestedExitCode)
  })()
  return stoppingPromise
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function waitForHttp(record, url, timeoutMs) {
  const started = Date.now()
  while (Date.now() - started < timeoutMs) {
    if (record.exited) throw new Error(`${record.name} exited before becoming ready. See the logs above.`)
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(3_000) })
      if (response.ok) return
    } catch {
      // Not listening yet.
    }
    await sleep(500)
  }
  throw new Error(`${record.name} did not answer at ${url} within ${Math.round(timeoutMs / 1000)}s.`)
}

async function main() {
  const backendPort = parsePort("BACKEND_PORT", 43822)
  const frontendPort = parsePort("FRONTEND_PORT", 43821)
  if (backendPort === frontendPort) {
    throw new Error("BACKEND_PORT and FRONTEND_PORT must be different.")
  }

  const nodeMajor = Number.parseInt(process.versions.node.split(".")[0], 10)
  if (!Number.isInteger(nodeMajor) || nodeMajor < 20) {
    throw new Error(`Node.js 20+ is required (running ${process.version}).`)
  }

  console.log("[dev] Checking dependencies...")
  const python = findPython()
  checkBackendDependencies(python)
  checkFrontendDependencies()
  console.log(`[dev] ${python.version} -> ${python.command}`)
  console.log("[dev] Frontend dependencies found.")

  console.log("[dev] Checking ports...")
  await Promise.all([
    assertPortFree(backendPort, "Backend"),
    assertPortFree(frontendPort, "Frontend"),
  ])

  const config = probeBackendConfig(python)
  console.log(`[dev] Database: ${config.database}`)
  console.log(`[dev] Storage:  ${config.storage}`)

  console.log("[dev] Preparing SQLite database (migrations + default platforms)...")
  prepareDatabase(python)
  console.log("[dev] Database ready.")

  const corsOrigins = Array.isArray(config.cors) ? config.cors.filter(Boolean) : []
  if (!corsOrigins.includes("*")) {
    for (const origin of [`http://localhost:${frontendPort}`, `http://127.0.0.1:${frontendPort}`]) {
      if (!corsOrigins.includes(origin)) corsOrigins.push(origin)
    }
  }
  const backendEnv = childEnv({
    CORS_ORIGINS: corsOrigins.join(","),
  })
  const apiUrl = process.env.NEXT_PUBLIC_API_URL?.trim() || `http://localhost:${backendPort}`
  const frontendEnv = childEnv({ NEXT_PUBLIC_API_URL: apiUrl })
  console.log(`[dev] Frontend API base: ${apiUrl}`)

  console.log(`[dev] Starting FastAPI on ${HOST}:${backendPort}...`)
  const backend = startChild(
    "backend",
    python.command,
    [
      "-m",
      "uvicorn",
      "app.main:app",
      "--host",
      HOST,
      "--port",
      String(backendPort),
      "--reload",
      "--reload-dir",
      "app",
    ],
    { cwd: BACKEND_DIR, env: backendEnv },
  )

  console.log(`[dev] Starting Next.js on ${HOST}:${frontendPort}...`)
  const frontend = startChild(
    "frontend",
    process.execPath,
    [
      NEXT_BIN,
      "dev",
      "--turbopack",
      "--hostname",
      HOST,
      "--port",
      String(frontendPort),
    ],
    { cwd: WEB_DIR, env: frontendEnv },
  )

  await waitForHttp(backend, `http://${HOST}:${backendPort}/api/meta`, STARTUP_TIMEOUT_MS)
  console.log(`[dev] Backend ready: http://localhost:${backendPort} (docs: /docs)`)
  await waitForHttp(frontend, `http://${HOST}:${frontendPort}/dashboard`, STARTUP_TIMEOUT_MS)
  console.log(`[dev] Frontend ready: http://localhost:${frontendPort}`)
  console.log("[dev] Press Ctrl+C to stop both.\n")

  // Keep the process alive through the children's pipes until a signal arrives.
  await Promise.all(children.map((record) => record.exitPromise))
}

for (const signal of IS_WINDOWS ? ["SIGINT", "SIGTERM", "SIGBREAK"] : ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    if (stopping) return
    console.log(`\n[dev] ${signal} received.`)
    void shutdown(0)
  })
}

// Last-resort cleanup if Node exits without going through shutdown().
process.on("exit", () => {
  for (const record of children) {
    if (!record.exited) terminate(record, true)
  }
})

try {
  await main()
} catch (error) {
  console.error(`\n[dev] ${error instanceof Error ? error.message : error}`)
  if (children.length === 0) process.exit(1)
  await shutdown(1)
}
