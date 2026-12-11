<div align="center">

# JobAppliesTracker

> *No bloat. No ads. No subscriptions.  
 Runs on your machine or server.*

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
| Data | SQLite by default; PostgreSQL optional |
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
- Stage history (add, edit, remove entries), archive and restore

### Dashboard, Companies, Platforms, Calendar, Profile, Settings

- Dashboard widgets: counts, response rate, stage distribution, recent applications, platform ranking, weekly heatmap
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
jat stages
jat export --out applications.csv
```

Same validation, salary rules and stage history as the web app. `--json` is available on every command; exit codes are `0` success, `1` execution error, `2` misuse.

### MCP server (stdio)

A native MCP server exposes the same operations to AI hosts:

`search_applications`, `get_application`, `create_application`, `update_application`, `move_application`, `list_stages`, `application_stats`, `archive_application`, `restore_application`, `delete_application`.

Point your host at `backend/mcp.example.json` (adjust the paths) or run `python -m app.mcp_server` from `backend`. On first run it creates and seeds the local SQLite database, so no separate setup step is needed. The tool errors are written for the model to read and correct, and `delete_application` requires `confirm=true`.

## Setup (local SQLite, no Docker)

**Prerequisites:** Python 3.11+ and Node 20+ with pnpm.

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .          # optional: puts jat and jat-mcp on PATH
jat init                  # creates jobappliestracker.db and seeds default platforms
uvicorn app.main:app --reload
```

`backend/.env` is optional now: without it the API uses `sqlite:///./jobappliestracker.db`. Copy `.env.example` only to change the database, storage directory or CORS origins.

### 2. Frontend

```bash
cd frontend
pnpm install
pnpm dev
```

Open <http://localhost:3000>. `NEXT_PUBLIC_API_URL` defaults to `http://localhost:8000`.

### 3. Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest
cd frontend && pnpm test && pnpm build && pnpm test:e2e
```

The Playwright suite seeds its own disposable database with fictional applications.

## PostgreSQL (optional)

Existing PostgreSQL installations keep working:

```bash
cd backend
pip install -r requirements-postgres.txt
DATABASE_URL=postgresql://postgres:root@localhost:5432/jobtracker alembic upgrade head
```

A `postgresql://` URL uses the psycopg2 driver explicitly, which keeps URLs from older installations working with SQLAlchemy 2.1. Use `postgresql+psycopg://` if you prefer psycopg 3.

Docker Compose still runs the full stack with PostgreSQL:

```bash
docker compose up --build -d
docker exec jobappliestracker-backend alembic upgrade head
```

## Upgrading an existing installation

Migrations are additive; the local SQLite setup did not remove any column or table.

```bash
cd backend
jat init                      # idempotent: applies pending migrations
# or: alembic upgrade head
```

To bring an existing PostgreSQL database into the local SQLite file:

```bash
jat db backup --out before-upgrade.db                     # SQLite safety copy
jat db migrate-to-sqlite --source postgresql://user:pass@host/db --target ./jobappliestracker.db
```

The copy runs in one transaction, keeps primary keys and foreign keys, skips rows already present, and leaves the source untouched. Applications created before the `work_mode` column exist unchanged with an empty work mode.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./jobappliestracker.db` | SQLite path or PostgreSQL URL |
| `STORAGE_DIR` | `./storage` | Uploaded resumes |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated frontend origins |

The CLI accepts `--db <path-or-url>` to work against another database without touching `.env`.

## Security notes

- Production dependencies were audited with `pnpm audit --prod` (no known vulnerabilities); dev tooling advisories are tracked separately.
- Uploads are validated and stored with random file names inside `STORAGE_DIR`; traversal and absolute paths are rejected.
- The app has no authentication by design: run it on your machine or put it behind your own reverse proxy before exposing it.

## Project layout

```
backend/    FastAPI app, services, Alembic migrations, CLI (app/cli.py), MCP server (app/mcp_server.py), tests
frontend/   Next.js app (apps/web), shared UI package (packages/ui), unit and Playwright tests
```

## License

GPL-3.0. See [LICENSE](LICENSE).
