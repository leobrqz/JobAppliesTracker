# Running JobTracker locally

[Quick start](../README.md#quick-start) · [Resume Studio and Assistant](assistant.md)

## Configuration

Run `npm run dev` from the repository root. The runner applies database migrations, seeds default platforms and starts both services. Press Ctrl+C to stop them.

| Setting | Default | Where to set it |
| --- | --- | --- |
| `FRONTEND_PORT` | `43821` | Shell |
| `BACKEND_PORT` | `43822` | Shell |
| `DATABASE_URL` | `sqlite:///./jobappliestracker.db` | `backend/.env` |
| `STORAGE_DIR` | `./storage` | `backend/.env` |

Relative data paths start in `backend/`. The runner sets the frontend API address and allowed browser origins. See [the environment template](../backend/.env.example) for overrides.

## Command line

The [installation steps](../README.md#quick-start) install `jat` and `jat-mcp` in the backend virtual environment. Activate it from the repository root with `.\backend\.venv\Scripts\Activate.ps1` in PowerShell or `source backend/.venv/bin/activate` in a POSIX shell.

```sh
jat init
jat add --role "Backend Engineer" --company "Northstar" --mode remote
jat list --q Northstar --json
jat move 1 interview --note "Technical interview booked"
jat actions --overdue
jat stats
```

Use the IDs printed by your own commands. Run `jat --help` for the full list or `jat add --help` for command options. Pass `--db <path>` to work with another SQLite file.

Application summaries omit compensation and interview summaries omit meeting links and notes. Use `--json` for complete records. Keep those exports out of shared logs.

### Profile and AI

```sh
jat profile --lang en
jat memory add --kind achievement --scope resume --text "Automated monthly reconciliation with SQL."
jat memory list --q SQL --json
jat resumes
jat ask "Compare these two versions for the analyst role" --resume 1 --resume 2
jat ask "Save the analyst role at Northstar" --provider openai --json
```

Use `--thread` to continue a conversation and `--model` or `--effort` to override provider defaults. Review each proposal before using `jat apply <turn-id>` or `jat dismiss <turn-id>`.

### MCP

Configure your host with [the example configuration](../backend/mcp.example.json). Set `cwd` to the absolute path of `backend` and `command` to its virtual environment’s Python executable.

The server runs over stdio. It exposes application, document, stage, contact, reminder and backup tools. Connect only trusted hosts because these tools can modify local data.

## Backups

Use **Settings** or run the following commands with the virtual environment active.

```sh
jat backup --out ./backups/jobtracker.zip
jat export --out applications.csv
```

The ZIP includes SQLite records, conversations and stored files. CSV exports only the application table. Keep backups outside the repository and make a fresh one before upgrading or restoring.

Restoring replaces the current workspace. To restore a ZIP you have checked, run `jat restore-backup --in ./backups/jobtracker.zip --yes`.

## Development

The frontend uses Next.js and React in `frontend/apps/web`. The FastAPI backend lives in `backend/app` and uses SQLAlchemy and Alembic. Open the [interactive API reference](http://localhost:43822/docs) while the server is running.

Run backend tests from the repository root with the virtual environment active.

```sh
python -m pip install -r backend/requirements-dev.txt
cd backend
python -m pytest
```

Run frontend tests from the repository root. Playwright starts its own services on ports 3000 and 8000 and seeds a disposable database with fictional data.

```sh
cd frontend
pnpm test
pnpm --filter web build
pnpm exec playwright install chromium
pnpm test:e2e
```
