<div align="center">

<img src="frontend/apps/web/app/icon.svg" width="52" alt="">

# JobTracker

**Track every application, remember which resume you sent, and see who replies.**

[Quick start](#quick-start) · [Career workflows](guides/career.md) · [Resume Studio & AI](guides/assistant.md) · [CLI & MCP](guides/local.md#command-line) · [Backups](guides/local.md#backups)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/dashboard-dark.png">
  <img src=".github/assets/dashboard-light.png" width="100%" alt="JobTracker dashboard showing recent applications, upcoming interviews, response rate and hiring stages">
</picture>

</div>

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

[Development & testing](guides/local.md#development) · [Career workflows](guides/career.md) · [API docs](http://localhost:43822/docs) · [GPL-3.0](LICENSE)
