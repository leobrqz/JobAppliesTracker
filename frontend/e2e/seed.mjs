// Creates a disposable database with fictional applications for the UI tests.
import { spawnSync } from "node:child_process"
import { rmSync, mkdirSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

const rootDir = path.dirname(path.dirname(fileURLToPath(import.meta.url)))
const dbDir = path.join(rootDir, ".e2e")
const dbPath = path.join(dbDir, "e2e.db")
const python =
  process.platform === "win32"
    ? path.join(rootDir, "..", "backend", ".venv", "Scripts", "python.exe")
    : "python3"

rmSync(dbPath, { force: true })
mkdirSync(dbDir, { recursive: true })

function jat(args) {
  const result = spawnSync(python, ["-m", "app.cli", "--db", dbPath, ...args], {
    cwd: path.join(rootDir, "..", "backend"),
    encoding: "utf8",
  })
  if (result.status !== 0) {
    console.error(result.stdout, result.stderr)
    process.exit(result.status ?? 1)
  }
  return result.stdout
}

jat(["init"])
const ids = []
for (const args of [
  [
    "add",
    "--role",
    "Backend Developer",
    "--company",
    "Acme",
    "--mode",
    "remoto",
    "--regime",
    "CLT",
    "--stage",
    "application",
    "--status",
    "in_progress",
    "--applied",
    "2026-11-03",
    "--url",
    "https://acme.test/jobs/backend",
    "--json",
  ],
  [
    "add",
    "--role",
    "Product Designer",
    "--company",
    "Globex",
    "--mode",
    "hibrido",
    "--regime",
    "PJ",
    "--stage",
    "screening",
    "--status",
    "in_progress",
    "--applied",
    "2026-11-10",
    "--json",
  ],
  [
    "add",
    "--role",
    "Data Analyst",
    "--company",
    "Initech",
    "--mode",
    "presencial",
    "--regime",
    "CLT",
    "--stage",
    "offer",
    "--status",
    "offered",
    "--applied",
    "2026-10-21",
    "--salary",
    "8500",
    "--currency",
    "BRL",
    "--period",
    "monthly",
    "--json",
  ],
]) {
  ids.push(JSON.parse(jat(args)).id)
}

// Two history entries beyond the initial stage, so the dialog has something to show.
jat(["move", String(ids[0]), "screening", "--note", "Recruiter call"])
jat(["move", String(ids[0]), "interview", "--note", "Technical interview booked"])

console.log(`seeded ${dbPath}`)
