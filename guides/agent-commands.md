# Agent commands

How to drive the career assistant from the terminal (`jat`) and from an MCP
host. Both interfaces call the same services as the web app, so validation,
draft review and approvals behave identically everywhere.

## Ground rules

- **Knowledge notes have three scopes.** `resume` and `chat` notes are shared
  with the model; `private` notes are the user's own and are never revealed to
  an MCP host.
- **Writes need explicit confirmation.** MCP note tools and proposal decisions
  require `confirm=true`. CLI deletions already use `--yes`.
- **Proposals are never auto-applied.** `ask` (or `revise`) returns a `pending`
  turn that must be approved with `apply` or dropped with `dismiss`.

## CLI

The assistant commands that already existed (`ask`, `memory`, `apply`,
`dismiss`, `profile`) are unchanged. The career commands below fill in the
gaps.

### Conversations

```sh
# List conversation threads, newest first.
jat threads
jat threads --json

# Show the turns of one conversation (thread id is a UUID).
jat turns 3f2c... --json
```

### Draft revision

Continue an existing draft in its original thread. `--draft` is the turn id of
the earlier `draft_resume` proposal.

```sh
jat revise --thread 3f2c... --draft 12 "Make the second experience stronger"
jat revise --thread 3f2c... --draft 12 - <<< "Shorten the summary"
```

The result is a new `pending` proposal. Approve or dismiss it with the existing
commands:

```sh
jat apply <turn-id> --version 1
jat dismiss <turn-id> --version 1
```

Use the current version printed by `jat turns`; decisions require `--version` so a stale review cannot apply an edited proposal.

### Analytics

```sh
jat insights            # career overview (applications, response rate, ...)
jat match 42            # match application 42 against the profile fallback
jat match 42 --resume 7 # match application 42 against resume 7
jat interviews          # interview history and analytics
jat interviews --job 42 # only for application 42
```

## MCP

The stdio server exposes the same workflows as tools. All mutating tools take a
`confirm` boolean that must be `true`.

### Knowledge

| Tool | Purpose |
|---|---|
| `list_knowledge_notes` | List `resume`/`chat` notes. `private` notes are hidden. |
| `create_knowledge_note` | Add a note (`confirm=true`). `scope=private` is rejected. |
| `update_knowledge_note` | Edit a note (`confirm=true` + current `version`). |
| `delete_knowledge_note` | Delete a note (`confirm=true` + current `version`). |

### Assistant

| Tool | Purpose |
|---|---|
| `ask_assistant` | Ask a question; returns a `pending` proposal. |
| `list_conversation_threads` | List threads, newest first. |
| `get_conversation_history` | List one thread's turns, oldest first. |
| `decide_turn` | `apply` or `dismiss` a proposal (`confirm=true` + current version). |

To revise a draft through MCP, call `ask_assistant` with both `thread` and
`draft_id`.

### Analytics

| Tool | Purpose |
|---|---|
| `career_overview` | Job/resume analytics overview. |
| `match_job` | Match a job against one selected resume or the profile fallback. |
| `rank_saved_jobs` | Rank up to five saved jobs using `cv_scope=profile` or an explicit `resume_id`. |
| `interview_history` | Interview history, optionally scoped to one job. |

These tools use the current `app.services.insights` and `app.services.interviews` services. Ranking returns short score summaries and never includes CV text.
