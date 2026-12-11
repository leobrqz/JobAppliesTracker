import { defineConfig, devices } from "@playwright/test"
import path from "node:path"

const rootDir = __dirname
const dbPath = path.join(rootDir, ".e2e", "e2e.db")
const python =
  process.platform === "win32"
    ? path.join(rootDir, "..", "backend", ".venv", "Scripts", "python.exe")
    : "python3"

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `"${python}" -m uvicorn app.main:app --host 0.0.0.0 --port 8000`,
      cwd: path.join(rootDir, "..", "backend"),
      env: { DATABASE_URL: `sqlite:///${dbPath.replace(/\\/g, "/")}` },
      url: "http://localhost:8000/api/meta",
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "pnpm --filter web start",
      cwd: rootDir,
      url: "http://localhost:3000/applications",
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
})
