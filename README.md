<div align="center">

# JobAppliesTracker

> *No bloat. No ads. No subscriptions.  
 Runs on your machine, with one local database file.*

[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react)](https://react.dev/)
[![Next.js](https://img.shields.io/badge/Next.js-16-black?logo=next.js)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.167-009688?logo=fastapi)](https://fastapi.tiangolo.com/)
[![SQLite](https://img.shields.io/badge/SQLite-local-003B57?logo=sqlite)](https://sqlite.org/)

Track applications across platforms, manage companies, schedule interviews, and see where your pipeline stands. All in one place.

</div>

---

**WIP.** This is a work in progress. It is stable to use, but breaking changes are possible. Database migrations support schema updates across versions.

## Stack

| Layer | Tech |
|-------|------|
| Frontend | Next.js 16, React 19, Tailwind CSS, shadcn/ui, Turborepo |
| Backend | FastAPI, SQLAlchemy, Alembic |
| Data | SQLite (a single local file) |
| Interfaces | Web UI, `jat` CLI, MCP server over stdio |
| Testing | Vitest + React Testing Library, Pytest, Playwright |

## Features

### Applications (spreadsheet view)

The applications page is a compact spreadsheet:

- Columns for company, role, work mode, regime/contract, platform, stage, status and applied date, with sticky header and sortable columns
- Edit **work mode** and **status** directly in the row; click the stage badge to open its history
- Search without worrying about accents or case; combine with status, stage, platform, company and archived filters
- Column preferences and compact row density (Settings)
- Create/edit: company, role, platform, posting URL, work mode, regime, seniority, salary and currency, applied date, stage, status, resume
- **Save a job before applying**: use *Save Job* to keep a posting as a pre-application bookmark, then *Mark as applied* from the table when you submit
- **Quick capture from a URL**: paste a posting URL, review the detected title, company, mode, contract and salary, copy the job description, and save. URL and company/role duplicates are flagged before saving
- **Documents per application**: attach resumes, cover letters, portfolios or other files in the application details
- Stage history (add, edit, remove entries), archive and restore
- **Actions and contacts per application**: follow-up tasks with deadlines, reminders, priority and checklists, plus recruiter/hiring-manager contacts with email, phone and profile links
- **Local reminders**: opt-in browser notifications and in-app toasts when an action's reminder time arrives, plus a sidebar bell with due and upcoming reminders. JobTracker checks every minute and only while it is open in a browser tab: there is no background service, so nothing fires once the app is closed. Without notification permission (or with it blocked) the in-app reminders still appear. Browsers expose system notifications only on localhost or HTTPS
- **Custom pipeline stages** in Settings: add, rename, reorder or delete stages. Renaming updates every application and history entry; stages still in use cannot be deleted, so history is preserved

### Dashboard, Companies, Platforms, Calendar, Profile, Settings

- Dashboard widgets: counts (including saved jobs), response rate, stage distribution, monthly application timeline, recent applications, platform ranking, weekly heatmap, each with a meaningful empty state
- Companies and platforms directories with templates; renaming a company keeps linked applications in sync
- Calendar of interviews, assessments, projects and meetings
- Reusable profile data, CV uploads and structured profile sections
- Display preferences: 12h/24h, timezone, locale, dashboard widgets, table columns and density

### CLI

```bash
jat init
jat add -r "Backend Developer" -c "Acme" --mode remoto --regime CLT \
  --applied 2026-12-01 --url https://acme.test/jobs/1
jat list --q acme --status active
jat move 1 interview --note "Technical interview booked"
jat platforms
jat capture --url https://acme.test/jobs/1 --save
jat stages
jat stage-add --name "technical interview"
jat stage-edit 7 --name "team fit"
jat documents 1
jat document-add 1 --file ./cover.pdf --type cover_letter
jat document-edit 1 --name "Cover letter — Acme" --type cover_letter
jat companies
jat company-add --name "Acme" --website https://acme.test
jat appointment-add --title "Technical interview" --type interview   --starts-at 2026-12-20T10:00:00 --application-id 1
jat contact-add --application-id 1 --name "Ana Souza" --role recruiter --email ana@acme.test
jat action-add --application-id 1 --title "Send salary expectation" --due 2026-12-15 \
  --remind 2026-12-14T09:00:00 --priority high --check "Review CV" --check "Send email"
jat actions --overdue
jat action-done 3
jat resumes
jat resume-add --name "Main CV" --file ./cv.pdf
jat export --out applications.csv
jat backup --out ./jat-backup.zip
jat restore-backup --in ./jat-backup.zip --yes
```

Same validation, salary rules, company linking and stage history as the web app. `--json` is available on every command; exit codes are `0` success, `1` execution error, `2` misuse.

### MCP server (stdio)

A native MCP server exposes the same operations to AI hosts:

Applications: `search_applications`, `get_application`, `create_application`, `update_application`, `move_application`, `archive_application`, `restore_application`, `delete_application`, `list_stages`, `application_stats`, `list_application_history`, `update_application_history`, `delete_application_history`.
Capture: `preview_job_url`, `check_job_duplicates`.
Documents: `list_application_documents`, `create_application_document`, `update_application_document`, `download_application_document` (base64, size-limited), `delete_application_document`.
Backup: `create_backup`, `restore_backup` (base64 ZIP with database and attachments), `export_applications_csv`.
Stages: `list_stages`, `create_stage`, `update_stage`, `reorder_stages`, `delete_stage`.
Companies: `list_companies`, `create_company`, `update_company`, `delete_company`.
Platforms: `list_platforms`, `create_platform`, `update_platform`, `delete_platform`.
Appointments: `list_appointments`, `create_appointment`, `update_appointment`, `delete_appointment`.
Actions: `list_actions`, `get_action`, `create_action`, `update_action`, `delete_action`, `add_checklist_item`, `update_checklist_item`, `delete_checklist_item`.
Contacts: `list_contacts`, `create_contact`, `update_contact`, `delete_contact`.
Resumes: `list_resumes`, `create_resume` (base64, max 10 MB), `update_resume`, `archive_resume`, `restore_resume`, `delete_resume` (file paths are never exposed; binary download stays in the CLI).

Point your host at `backend/mcp.example.json` (adjust the paths) or run `python -m app.mcp_server` from `backend`. On first run it creates and seeds the local SQLite database, so no separate setup step is needed. The tool errors are written for the model to read and correct, and `delete_application` requires `confirm=true`.

## Setup (local SQLite)

**Prerequisites:** Python 3.11+ and Node 20+ with pnpm. No Docker, no database server.

### 1. Install dependencies (once)

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .          # optional: puts jat and jat-mcp on PATH
cd ../frontend
pnpm install
cd ..
```

### 2. Start everything

From the repository root:

```bash
npm run dev
```

That single command:

- checks the Python interpreter, the installed backend packages and the frontend dependencies, with an actionable message when something is missing;
- creates `backend/jobappliestracker.db` when needed, applies pending Alembic migrations and seeds the default platforms (`jat init`); existing data is never deleted;
- starts FastAPI on <http://localhost:43822> and Next.js on <http://localhost:43821>;
- waits until both are responding, and stops only those two processes when you press Ctrl+C (or when one of them fails).

Open <http://localhost:43821>. The frontend is given `NEXT_PUBLIC_API_URL=http://localhost:43822` automatically (the API also serves docs at <http://localhost:43822/docs>). To use other ports, override both explicitly:

```bash
BACKEND_PORT=43922 FRONTEND_PORT=43921 npm run dev
```

PowerShell: `$env:BACKEND_PORT=43922; $env:FRONTEND_PORT=43921; npm run dev`. The runner fails with a clear message instead of starting when either port is already occupied.

`backend/.env` is optional: without it the API uses `backend/jobappliestracker.db`. Copy `.env.example` only to change the database path, storage directory or CORS origins. The dev runner adds the frontend URL to the allowed CORS origins. The default is resolved from the backend directory, so the web app, the CLI and the MCP server open the same file no matter where they are started.

### 3. Run services manually (optional)

These commands bypass the runner and use the app's historical pair, API `8000` and UI `3000`. Change both ports and set `CORS_ORIGINS` / `NEXT_PUBLIC_API_URL` if you use other ports.

```bash
# Terminal 1
cd backend
source .venv/bin/activate   # Windows: .venv\Scripts\activate
jat init
uvicorn app.main:app --reload

# Terminal 2
cd frontend
pnpm dev
```

### 4. Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest
cd frontend && pnpm test && pnpm build && pnpm test:e2e
```

The Playwright suite seeds its own disposable database with fictional applications.

## Upgrading an existing installation

Migrations are additive and never drop user data. The `work_mode` column added by the latest migration is nullable, so older applications are kept exactly as they were.

```bash
cd backend
jat db backup --out before-upgrade.db   # optional; uses the SQLite backup API (WAL-safe)
jat init                                # applies pending migrations; safe to rerun
# or: alembic upgrade head
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `backend/jobappliestracker.db` | SQLite file path or `sqlite:///` URL (relative paths resolve from `backend/`) |
| `STORAGE_DIR` | `backend/storage` | Uploaded resumes and attachments (relative paths resolve from `backend/`) |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated frontend origins |
| `TRUSTED_HOSTS` | — | Extra Host values accepted for browser writes (loopback is always accepted) |

The CLI accepts `--db <path>` to work against another database without touching `.env`.

## Security notes

- Production dependencies were audited with `pnpm audit --prod` (no known vulnerabilities); dev tooling advisories are tracked separately.
- Uploads are validated and stored with random file names inside `STORAGE_DIR`; traversal and absolute paths are rejected. Document downloads derive a safe base name from untrusted metadata, and CLI CSV exports neutralize spreadsheet formulas.
- Job URL capture fetches only public http/https pages on ports 80/443, blocks local, CGNAT and private addresses, and connects to the exact IP it validated (defeating DNS rebinding) on every redirect. It limits time and response size and treats page content as untrusted data.
- Every state-changing request rejects cross-site browser requests and untrusted Host values (Origin/Referer/Sec-Fetch-Site); CLI and MCP clients, which send no Origin, keep working. Restore verifies the attachment count, size and SHA-256 of every stored file (including resumes) plus every document row before swapping data, and keeps at most five pre-restore safety backups. Legacy backups without hashes still pass the count/size checks and restore when complete; restore reports `integrity: legacy-count` in that case (`sha256` for new backups). The dev runner and the manual API runner bind to localhost by default.
- Full ZIP backups are available in the API, the CLI (`jat backup` / `jat restore-backup`) and MCP (`create_backup` / `restore_backup`; base64 with the same 200 MB upload limit). `jat db backup` remains a SQLite-only copy.
- The app has no authentication by design: run it on your machine or put it behind your own reverse proxy before exposing it.

## Project layout

```
backend/    FastAPI app, services, Alembic migrations, CLI (app/cli.py), MCP server (app/mcp_server.py), tests
frontend/   Next.js app (apps/web), shared UI package (packages/ui), unit and Playwright tests
```

## License

GPL-3.0. See [LICENSE](LICENSE).
