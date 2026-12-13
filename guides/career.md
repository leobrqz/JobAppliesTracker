# Career workflows

JobTracker keeps your search in one place: the postings you save, the resume you sent, the conversations that follow and what you learned from each outcome. The features below build on that record. They are optional, and everything works without connecting another account.

## Set up once

1. Start the app with `npm run dev` and open [localhost:43821](http://localhost:43821).
2. Add your profile, experience, projects and skills. The assistant and interview practice use these records as their source of truth.
3. Optional: connect Codex, OpenAI or Anthropic in **Settings** if you want AI drafting and evaluation. Without a provider, tracking, resume checks and exports still work. See [what the model receives](assistant.md#what-the-model-receives).
4. Optional: pair the browser extension so you can save postings and fill applications from the page you are on. See [Browser extension](#browser-extension).

## A weekly rhythm

1. **Save the posting.** Import the URL, record the platform and move the role to the stage it is really in.
2. **Choose a resume.** Compare the posting with your profile, adjust the draft, and link the exact file you sent. Keeping versions separate is what makes the later numbers useful.
3. **Apply, then log it.** Add the date, the contact and the next follow-up. A saved job is not yet an application.
4. **Work the follow-ups.** Use the dashboard and reminders to see what is waiting on you rather than on them.
5. **Review the results.** Open insights to see which resumes, platforms and stages lead to replies and interviews.
6. **Prepare for interviews.** Practice with the posting and your own experience, then keep the questions and feedback with the application.
7. **Write down what you learned.** A short memory entry after each stage keeps the next application from starting from zero.

## Career insights

Insights summarize the applications already in your tracker. They are descriptive, not predictions: response rate by resume, interviews by platform, conversion by seniority or technology, time between stages and the skills that appear most often in the roles you save.

Use them to answer practical questions:

- Does the focused resume get more replies than the general one?
- Which platform is worth the extra effort?
- Where do applications stall, at the first reply or after the first interview?
- Which skills should the next resume version make easier to find?

Small samples are noisy. Treat a handful of applications as a signal to keep watching, not as a verdict. If a chart looks surprising, open the underlying applications and check that the stages, dates and linked resumes are accurate.

## Interview practice

Interview practice uses a saved posting and your profile to generate realistic questions. You can work through technical and behavioral prompts, answer in your own words, and compare your answer with the experience you actually have.

A useful session:

1. Pick the application, not a generic role.
2. Start with the questions you would find hardest.
3. Answer out loud, then write the short version you would actually say.
4. Note the evidence you were missing: a metric, a decision, a trade-off or a result.
5. Add that evidence to your profile or memory so the next resume can use it.

Feedback is a prompt for reflection, not a score. Keep the questions that came up in real interviews with the application so the record stays accurate.

## Career memory

Career memory is a searchable collection of the facts and preferences you want to reuse: achievements, working style, target roles, languages, locations and decisions about past applications. It supplements your structured profile; it does not replace it.

- Mark each entry as private or shareable. Private entries are excluded from AI context and from anything generated for an application.
- Keep entries short and factual. "Reduced checkout latency by 30% by replacing a synchronous call" is more useful than "great at performance".
- Update an entry when the facts change instead of adding a near-duplicate.
- Review new suggestions before saving them. Nothing should enter memory without your approval.

Private notes and documents stay on your machine. They are not sent to a model unless you explicitly choose to share them with a provider you configured.

## Browser extension

The extension lets you save the posting you are looking at, check it against your profile and fill application forms with the details already in JobTracker. It runs locally and talks to your local app.

To install it:

1. Open the `extension/` folder in this repository. It contains the unpacked extension and its own short README.
2. In Chrome or Edge, open the extensions page, enable developer mode and choose **Load unpacked**. Select that folder.
3. Open JobTracker, go to **Settings**, and start the browser extension pairing flow. Copy the pairing value shown there into the extension when asked.
4. Keep the app running while you use the extension. If the connection stops, pair again from Settings.

Only save pages you are allowed to access. A saved posting is a draft until you review it, and form filling uses your profile data locally; check every field before submitting an application.

## AI evaluations

Changes to prompts, providers or models can look fine in one chat and perform worse across real cases. The evaluation suite runs fixed profiles and postings through the AI features so a change can be compared on relevance, factual preservation, language quality, tool choice, latency and cost.

The cases are development fixtures, not your data. See [guides/ai-evals.md](ai-evals.md) for how to run the suite and read the results. Run it before changing a prompt that affects resumes, memory or interview feedback.

## Privacy boundaries

- Application records and documents are stored in local SQLite and files.
- AI providers are optional. When configured, only the context needed for the request is sent.
- Private notes and private memory entries are excluded from model context.
- The extension is paired explicitly from Settings and can be disconnected there.
