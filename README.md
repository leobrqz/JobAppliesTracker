<div align="center">

<img src="frontend/apps/web/app/icon.svg" width="52" alt="">

# JobTracker

**Track every application, remember which resume you sent, and see who replies.**

[Windows portable app](#windows-portable-app) · [Quick start](#quick-start) · [Career workflows](guides/career.md) · [Resume Studio & AI](guides/assistant.md) · [CLI & MCP](guides/local.md#command-line) · [Backups](guides/local.md#backups)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/dashboard-dark.png">
  <img src=".github/assets/dashboard-light.png" width="100%" alt="JobTracker dashboard showing recent applications, upcoming interviews, response rate and hiring stages">
</picture>

</div>

## Windows portable app

Download **JobTracker-Windows-x64.zip** (version `vX.Y.Z`) from
[Releases](https://github.com/leobrqz/JobAppliesTracker/releases/latest),
extract it to any writable folder with a space-safe path, and double-click
**JobTracker.exe**. No installation, terminal, Python, Node.js or developer
tools are required: a single bundled local service serves the compiled static
interface and the API on loopback only. The launcher shows a startup screen, opens the app in your
browser, stays in the Windows notification area (system tray), and provides
**Open JobTracker**, **Open data folder**, **Check for updates** and **Stop and
exit**.

Your records, attachments, configuration and optional AI API keys live in the
`data` folder next to `JobTracker.exe` (`data/jobappliestracker.db`,
`data/storage/`, `data/.env`, `data/logs/`). Updates replace only `app/` and
`JobTracker.exe` (plus README/license files); `data/` is never touched.

### Updates

The app checks the latest **stable** release of
[leobrqz/JobAppliesTracker](https://github.com/leobrqz/JobAppliesTracker/releases)
in the background without blocking startup. In **Settings → Updates** you see
the current version and, when one is available, a single
**Update to vX.Y.Z and restart** action. The package is downloaded over HTTPS
from this repository's GitHub release and verified before anything is
executed:

- only non-draft, non-prerelease stable tags (`vX.Y.Z`) from this repository
  are accepted, and redirects must stay on HTTPS GitHub hosts;
- `update-manifest.json` must carry a valid Ed25519 signature from the project
  release key (`update-manifest.sig`; public key embedded in the app, private
  key kept offline outside the repository);
- product, channel, platform (Windows x64), version/tag, package name, byte
  size, SHA-256 digest and payload `version.json` must all match;
- extraction rejects absolute paths, `..`, backslashes, symlinks, encrypted or
  duplicate/case-colliding entries, oversized archives, and any `data/`,
  database or `.env` content;
- downgrades and same-version reinstalls are refused.

The launcher stops the old services, moves the old `app/` and launcher to a
rollback backup inside `data/updates/`, installs the new files and relaunches.
If the new version fails to start, the launcher restores the previous version
and relaunches it with `data/` untouched. Offline or failed checks never block
normal use; retry later or update manually by downloading the new ZIP and
copying your `data` folder into it. See
[guides/portable.md](guides/portable.md) for user details and
[guides/releases.md](guides/releases.md) for the maintainer release process.

The launcher is not commercially code-signed, so Windows SmartScreen may warn
on first run; verify the published SHA-256 hashes if you want extra assurance.
Portable packaging is Windows x64 only; macOS/Linux and the CLI/MCP workflows
continue to run from source as below.

## From a saved job to an offer

- **Save a posting.** Import a job URL, then move the role through your own stages in a table or Kanban board.
- **Tailor your resume.** Check the posting against your experience, edit the draft and link the exact PDF or DOCX to the application.
- **Follow up.** Keep interviews, reminders and recruiter contacts with the job. See which platforms lead to offers.
- **See what works.** Compare response and interview rates by resume, platform, seniority and stage before you apply again.
- **Prepare for the conversation.** Rehearse interview questions drawn from the posting and your experience, and keep the feedback that helps next time.
- **Keep context you control.** A searchable career memory brings experience, preferences and past decisions together, with each item marked private or shareable by you.

## Quick start

Install **Python 3.11+**, **Node.js 20.9+** and **pnpm 10**. From the repository root, run the commands for your system.

<details open>
<summary><strong>Windows · PowerShell</strong></summary>

```powershell
python -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install -e ./backend
pnpm --dir frontend install
npm run dev
```

</details>

<details>
<summary><strong>macOS & Linux</strong></summary>

```sh
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -e ./backend
pnpm --dir frontend install
npm run dev
```

</details>

Open **[localhost:43821](http://localhost:43821)**. On the next run, just use `npm run dev`.

## Connected workflows

- **Browser extension.** Install the local extension from the `extension/` folder, then pair it in **Settings** to save postings and fill applications while you browse. [Pairing and permissions](guides/career.md#browser-extension).
- **AI evaluations.** Contributors can compare prompts and models against fixed cases. See [guides/ai-evals.md](guides/ai-evals.md).

## Your data

JobTracker stores records in SQLite and documents on your machine. Keep the app on localhost because it has no sign-in screen.

AI is optional. You can track jobs, check resume coverage and export documents without a key. [See what gets shared](guides/assistant.md#what-the-model-receives) before connecting Codex, OpenAI or Anthropic. Private notes and documents stay on your machine and are not sent to a model unless you choose to share them.

---

[Development & testing](guides/local.md#development) · [Portable app](guides/portable.md) · [Release process](guides/releases.md) · [Career workflows](guides/career.md) · [API docs](http://localhost:43822/docs) · [GPL-3.0](LICENSE)
