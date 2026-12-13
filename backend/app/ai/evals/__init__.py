"""Automated AI evaluations for JobAppliesTracker (phase 4).

Runs as ``python -m app.ai.evals`` from the ``backend`` directory. Offline runs
are deterministic and need no network or API keys; live runs are opt-in and
call real providers to measure quality, latency, tokens and cost.

``pydantic-evals`` is required only by this CLI, never by the FastAPI runtime.
"""

__version__ = "0.1.0"
