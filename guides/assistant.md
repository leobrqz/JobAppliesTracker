# Resume Studio and Assistant

[Back to JobTracker](../README.md)

## Tailor a resume

1. In **Resume studio**, pick a job or paste its description. Start from your profile, a saved resume or an uploaded PDF or DOCX.
2. Choose **Analyze resume**. Select a requirement to inspect the supporting text. Adjust the requirements if the job description gives a misleading impression of what matters.
3. Choose **Tailor resume** and edit the draft. For AI editing, open **Review & rewrite**, select the notes you want to share and enter any specific changes. **Request changes** revises the proposal before you accept it.
4. Check the names, dates, skills and numbers before you export.

The score estimates how well the document covers the posting. It does not predict an employer’s screening result.

| To do this | Choose |
| --- | --- |
| Keep a new PDF or DOCX in your resume library | **Save to profile** |
| Record which version you sent | **Save to profile → Link to job** |
| Keep a supporting file alongside the job | **Attach to job** |
| Get a file on your device | **Download** |

Linking a version to a saved job marks it as planned. Linking one to an application records the version used. Changing the link keeps the old file in the library. Nothing is sent to an employer.

## Connect a provider

| Provider | Setup |
| --- | --- |
| Codex | Install [Codex CLI](https://developers.openai.com/codex/cli/) and run `codex login` with ChatGPT under the account running the backend. This uses your ChatGPT allowance. |
| OpenAI | Set `OPENAI_API_KEY` in `backend/.env`. |
| Anthropic | Set `ANTHROPIC_API_KEY` in `backend/.env`. |

For direct API use, copy [the environment template](../backend/.env.example) if you don’t already have a `backend/.env` file. Restart the backend after editing it. API billing is separate from ChatGPT.

Choose a model and reasoning effort in the app. Codex uses a temporary read-only session with tools disabled. The backend validates proposed actions for all three providers.

## Work with the assistant

In **Assistant**, select **Resume** to attach up to two saved files. You can also start from **Profile → Ask assistant**. Scanned files need transcription in Resume Studio first.

Here are a few questions to try.

- “Which version makes a stronger case for the analyst role at Northstar?”
- “Shorten the summary and lead with the SQL project.”
- “I applied today. Record that I sent Analyst.pdf for job #12.”
- “What was my response rate last month?”

Review a proposed change before selecting **Apply** or **Save to profile**. **History** lets you reopen a conversation. Deleting a chat removes its pending proposals and keeps changes you already approved.

## What the model receives

**Knowledge** stores reusable achievements, project details, preferences and writing notes. Import a Markdown or text file with one bullet or paragraph per note. Select the entries to keep. Imported notes default to private.

| Visibility | Chat | Resume Studio |
| --- | --- | --- |
| Private | Excluded | Excluded |
| Chat only | Available | Excluded |
| Chat & resumes | Available | Select before sending |

**Chat** sends only your latest message, the selected provider, model and reasoning effort, attached resume IDs, chosen mentions and extracted file text. The server adds up to 32 recent turns (capped at 16,000 characters), attached resume text and the relevant draft. It retrieves up to eight non-private notes when a tool requests knowledge; profile details, job matches, search results and metrics are loaded only when relevant tools are called. A turn can use up to 24 sequential tool calls. Depending on configuration, providers include Codex, OpenAI and Anthropic; each turn uses your selected provider.

Semantic memory is opt-in: note text is sent to OpenAI for embeddings only when you index that note, and search text is sent only when you enable semantic search. Vectors are cached locally. Private notes are excluded from prompts, memory search and embeddings. Write tools prepare proposals; review and explicitly approve each change before it is applied. Reads and tool calls do not approve writes.

**Resume Studio** sends the draft, posting, instructions and up to eight selected notes for an AI rewrite. Scanned imports ask before sending page images.

Switching providers shares recent conversation context with the newly selected provider. Removing attachments or changing note visibility affects future retrieval. It does not erase text already in conversations, drafts or backups.
