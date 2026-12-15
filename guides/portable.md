# Windows portable app

[Back to README](../README.md) · [Release process](releases.md)

## Download and run

1. Open [Releases](https://github.com/leobrqz/JobAppliesTracker/releases/latest)
   and download `JobTracker-Windows-x64-<version>.zip` (plus
   `SHA256SUMS.txt` if you want to verify it).
2. Extract the whole ZIP to a writable folder, for example `D:\Apps\JobTracker`.
3. Double-click `JobTracker.exe`. It shows a short startup screen, starts the
   bundled FastAPI service on loopback, which also serves the static web
   interface on a single port (default `43822`, or a free port if busy), opens
   your browser, and stays in the system tray. Database migrations and seeding
   run before the service accepts requests.
4. Use the tray icon to reopen the app, open the data folder, jump to updates
   or stop the services. Closing the browser tab does not stop the app.

No Python, Node.js, pnpm, terminal or Windows installer is needed. The public
ports are bound to `127.0.0.1` only, and the app has no sign-in screen, so do not
port-forward or expose those ports.

### Package layout

```
JobTracker-Windows-x64/
  JobTracker.exe          launcher, tray icon, updater coordinator, rollback
  app/                    replaceable application files
    version.json
    config.example.env
    backend/              bundled FastAPI backend + Alembic resources
    frontend/             bundled static Next.js export (HTML/CSS/JS/fonts)
                          served by the backend; no Node.js runtime is bundled
  README.md, LICENSE, THIRD_PARTY_NOTICES.md
  data/                   created on first run; never replaced by updates
```

### Process lifecycle

The launcher places the bundled backend and its child processes in a
per-instance Windows Job Object configured with kill-on-close. If the launcher
exits, crashes or is terminated, Windows closes the job handle and stops the
backend tree, releasing its loopback port and files. The browser, a second
launcher instance, the update relaunch process and unrelated programs are not
placed in that job.

### Data, settings and secrets

| Path | Purpose |
| --- | --- |
| `data/jobappliestracker.db` | SQLite database: applications, profile, history, settings |
| `data/storage/` | Uploaded resumes, attachments and documents |
| `data/.env` | Optional configuration and AI API keys (copied from `app/config.example.env` on first run) |
| `data/logs/` | `launcher.log`, `backend.log` (a legacy `frontend.log` may remain from older versions) |
| `data/updates/` | Temporary downloads, rollback backup and staged update files |

Everything personal stays outside `app/` and `JobTracker.exe`. To back up or
move the app, copy the whole folder or use **Settings → Data & backups**.
Browser-only preferences (theme, table columns, time/date format) live in your
browser storage for the loopback origin. Secrets in `data/.env` are never
logged by the launcher. AI keys take effect after restarting JobTracker (tray →
Stop and exit, then start `JobTracker.exe` again).

The portable package contains no real databases, `.env`, API keys, uploaded
documents or development dependencies. `backend/storage/` and
`backend/jobappliestracker.db` from a development checkout are never bundled.

## Updates

- **Automatic check:** when the launcher starts the backend, a daemon thread
  checks the latest stable GitHub release shortly after startup and every six
  hours. It never blocks startup or normal API requests. Offline failures are
  shown in **Settings → Updates** and can be retried there.
- **Install and reopen:** when a newer version is available, click
  **Update to vX.Y.Z and restart**. The backend downloads the ZIP to
  `data/updates/`, verifies the signed manifest and SHA-256 digest, checks the
  package layout/version/platform and extracts it to a temporary stage. It
  writes `data/update/apply-request.json`; the launcher stops the local service,
  moves the current `app/` and launcher to `data/updates/backup-<old>-<time>/`,
  installs the staged files and `JobTracker.exe`, writes a pending marker and
  relaunches. The new launcher deletes the pending marker and backup only
  after the local service and interface answer successfully.
- **Verification:** stable `vMAJOR.MINOR.PATCH` releases only, from
  `leobrqz/JobAppliesTracker`, fetched over HTTPS with redirects limited to
  GitHub hosts. `update-manifest.json` is signed with Ed25519
  (`update-manifest.sig`); the public key is embedded in
  `backend/app/services/updater.py` and the private key stays outside the
  repository. Product, channel, platform, version, tag, asset name, byte size,
  SHA-256, release URL and payload `version.json` are cross-checked. Archive
  extraction rejects path traversal, absolute/backslash paths, symlinks,
  encrypted entries, duplicates/case collisions, oversized archives, unexpected
  top-level files, and any `data/`, database, `.env`, `__pycache__` or key
  material. Downgrades and same-version reinstalls are rejected.
- **Failure and rollback:** network, signature, hash, layout or disk failures
  before the swap leave the running version and `data/` untouched. If the new
  version fails to start (migration error, API/UI timeout or early exit), the
  new launcher restores the previous `app/` and launcher from the backup,
  records the reason in `data/update/last-error.json`, relaunches the previous
  version and keeps all profile data. If rollback itself cannot complete, the
  launcher shows the data path and points to a manual download.
- **Manual update / offline machine:** stop JobTracker from the tray, download
  the new ZIP from Releases, extract it to a new folder and copy your old
  `data` folder into it (or replace only `app\` and `JobTracker.exe` in a copy
  of the folder while keeping `data`). Verify `SHA256SUMS.txt` before running.

### Real limitations

- Only this Windows x64 portable package auto-updates. Source checkouts
  (`npm run dev`) show the update card in development mode and do not
  self-replace.
- The launcher is not code-signed with a commercial Windows certificate, so
  SmartScreen reputation warnings are expected on fresh downloads.
- Update checks use GitHub's unauthenticated API from each machine; heavy
  shared-IP use may hit GitHub rate limits, which the UI reports and allows
  retrying later.
- There is no silent background installation: the app briefly closes and
  relaunches to apply an update.
- Key rotation is not automatic: builds embed one public key. Replacing the
  release key requires shipping a new version signed with the old key, then
  switching future releases to the new key.
- Codex CLI integration uses a locally installed Codex login if present; it is
  not bundled. OpenAI/Anthropic features require keys in `data/.env`.
- The browser extension is configured separately in Settings using the API URL
  shown there; dynamic loopback ports are included in that address.
