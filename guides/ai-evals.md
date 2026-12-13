# AI evaluations

The evaluation suite measures resume tailoring and assistant routing against a small, bilingual set of fictional Portuguese and English profiles, job posts and memory notes. It does not read the application database. The offline command makes no network requests and needs no provider keys.

## Install and run offline

From `backend`:

```powershell
python -m pip install -e ".[dev]"
python -m app.ai.evals
```

The default run compares two strategies on the same Pydantic Evals dataset:

- `offline-copy-baseline` keeps the source resume unchanged.
- `offline-production-tailor` uses the application's real resume analysis and tailoring services, plus a deterministic reference router.

Evaluators report skill evidence, natural writing, factual and number retention, note-scope permissions, private-data exclusion, tool action and arguments, and a structural quality proxy. Boolean checks are treated as assertions; a failed task, evaluator or assertion returns a non-zero exit code. The report contains aggregate scores and never prints fixture text.

Useful options:

```powershell
python -m app.ai.evals --case resume_pt_backend --case routing_metrics_en
python -m app.ai.evals --list-prompts
python -m app.ai.evals --json --quiet
```

## Optional live comparison

Live evaluation is explicit. It sends only the fictional fixture data to the selected provider. Resume cases contain a fictional profile, a job post and notes whose scope is `resume`; routing cases contain only the fictional question. Private and chat-only notes are excluded. The live task uses the same Pydantic AI provider registry as the assistant rather than a separate HTTP client.

Configure `OPENAI_API_KEY` and `OPENAI_MODEL`, or `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL`, in `backend/.env`, then run:

```powershell
python -m app.ai.evals --live --provider openai
python -m app.ai.evals --live --provider anthropic --compare-prompts
```

The prompt registry pins `v1` and `v2` for resume and routing. `--compare-prompts` runs the matching pairs (`v1/v1` and `v2/v2`) against the same selected cases. Prompt IDs include a content hash; `--list-prompts` shows the available versions and hashes. Use `--resume-prompt` and `--routing-prompt` to select one pair. `--model` and `--effort` override the configured model selection.

Live reports include measured latency and provider-reported input/output tokens when available. Cost is reported only when Pydantic AI can calculate it from the provider response; the suite does not estimate prices. Errors omit prompts, response bodies and credentials. Live runs can incur provider charges.

The CLI does not configure Logfire or export evaluation traces. If you add Pydantic Evals tracing separately, its per-case spans can include inputs and outputs ([Logfire integration](https://pydantic.dev/docs/ai/evals/how-to/logfire-integration/)); keep that tracing limited to these fictional fixtures.

## Optional telemetry

Telemetry is disabled unless explicitly enabled. Install the optional packages from `backend`:

```powershell
python -m pip install -e ".[observability]"
```

In `backend/.env`, choose one or both exporters:

```dotenv
JAT_OBSERVABILITY=1
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
LOGFIRE_TOKEN=your-logfire-token
JAT_OBSERVABILITY_SERVICE=jobappliestracker
```

`JAT_OBSERVABILITY=1` enables local OpenTelemetry console metrics when the SDK is installed. An OTLP endpoint enables OpenTelemetry metrics and traces; use `https://` for a TLS endpoint. A `http://` endpoint uses an insecure gRPC connection, so limit it to a trusted local collector ([OTLP exporter spec](https://opentelemetry.io/docs/specs/otel/protocol/exporter/)). `LOGFIRE_TOKEN` enables sanitized request spans through Logfire. Values in `backend/.env` work; process environment variables take precedence. The optional dependencies are loaded lazily; missing telemetry packages do not prevent the API from starting.

Telemetry records only the HTTP method, route template, status, duration and exception class. It never records request or response bodies, query strings, headers, cookies, full unmatched paths, prompts, model outputs, keys, IP addresses or profile data. Route IDs are reduced to templates such as `/jobs/{id}`; unmatched requests use `/{unmatched}`. The application does not enable Pydantic AI prompt tracing.
