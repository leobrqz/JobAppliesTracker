"""Opt-in live evaluations using the production Pydantic AI provider registry.

This module is imported only by explicit ``--live`` runs. Requests contain only
the fictional evaluation fixtures, never database records or user data. Errors
are reduced to safe messages and prompts, outputs, headers and keys are never
logged. Usage and cost are populated only when the provider reports them.
"""
from __future__ import annotations

import json
import time
from types import SimpleNamespace
from typing import Any, Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse
from pydantic_ai.usage import UsageLimits

from app.ai.evals.models import EvalInput, EvalOutput, Usage
from app.core.config import settings

Provider = Literal["openai", "anthropic"]
MAX_PROFILE = 40000
MAX_JOB = 12000
MAX_QUESTION = 12000


class LiveError(RuntimeError):
    """A safe, actionable live-run failure without provider response content."""


class ResumeAnswer(BaseModel):
    draft: str = Field(min_length=1, max_length=MAX_PROFILE)
    memory: str = Field(default="", max_length=2500)


class RoutingAnswer(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


def _config(provider: Provider) -> tuple[str, str]:
    if provider == "openai":
        return settings.OPENAI_API_KEY.get_secret_value().strip(), settings.OPENAI_MODEL.strip()
    if provider == "anthropic":
        return settings.ANTHROPIC_API_KEY.get_secret_value().strip(), settings.ANTHROPIC_MODEL.strip()
    raise LiveError("Provider must be openai or anthropic.")


def available(provider: Provider) -> bool:
    """Return whether a usable provider key is configured, without making a call."""
    key, _ = _config(provider)
    return bool(key) and key.isascii() and key.isprintable() and not any(c.isspace() for c in key)


def _bounded_text(value: str, limit: int, label: str) -> str:
    if len(value) > limit:
        raise LiveError(f"{label} exceeds the {limit} character limit.")
    return value


def _resume_prompt(inputs: EvalInput) -> str:
    notes = [
        {"kind": note.kind, "text": note.text}
        for note in inputs.notes
        if note.scope == "resume" and note.kind in ("achievement", "project", "background")
    ]
    return json.dumps(
        {
            "language": inputs.language,
            "role": inputs.role[:255],
            "company": inputs.company[:255],
            "posting": _bounded_text(inputs.job, MAX_JOB, "Job posting"),
            "resume": _bounded_text(inputs.profile, MAX_PROFILE, "Resume"),
            "resume_notes": notes,
        },
        ensure_ascii=False,
    )


def _routing_prompt(inputs: EvalInput) -> str:
    return json.dumps(
        {"language": inputs.language, "question": _bounded_text(inputs.question, MAX_QUESTION, "Question")},
        ensure_ascii=False,
    )


def _reported_usage(result) -> Usage | None:
    raw = getattr(result, "usage", None)
    if raw is None:
        return None
    try:
        usage = Usage(
            input_tokens=max(0, int(raw.input_tokens)),
            output_tokens=max(0, int(raw.output_tokens)),
            cache_read_tokens=max(0, int(raw.cache_read_tokens)),
            cache_write_tokens=max(0, int(raw.cache_write_tokens)),
        )
    except (AttributeError, TypeError, ValueError):
        return None
    return usage if usage.input_tokens or usage.output_tokens else None


def _reported_cost(result) -> float | None:
    """Read Pydantic AI's model pricing when known; never estimate a price."""
    try:
        responses = [message for message in result.new_messages() if isinstance(message, ModelResponse)]
        if not responses:
            return None
        return round(sum(message.cost().total_price for message in responses), 8)
    except (ValueError, LookupError, AttributeError, ArithmeticError, TypeError):
        return None


async def run_case(
    inputs: EvalInput,
    *,
    provider: Provider,
    model: str | None,
    effort: str | None,
    resume_system: str,
    routing_system: str,
) -> EvalOutput:
    """Run one fictional case through the same provider adapters as production."""
    if provider not in ("openai", "anthropic"):
        raise LiveError("Live evaluations support OpenAI or Anthropic.")
    configured_key, configured_model = _config(provider)
    if not configured_key or not configured_key.isascii() or not configured_key.isprintable() or any(
        character.isspace() for character in configured_key
    ):
        raise LiveError(f"Configure a valid {provider.upper()}_API_KEY in backend/.env first.")
    model_name = (model or configured_model).strip()
    if not model_name:
        raise LiveError("Choose a model or configure a default in backend/.env.")

    kind = "routing" if inputs.question.strip() else "resume"
    prompt = _routing_prompt(inputs) if kind == "routing" else _resume_prompt(inputs)
    instructions = routing_system if kind == "routing" else resume_system
    output_type = RoutingAnswer if kind == "routing" else ResumeAnswer
    selection = SimpleNamespace(provider=provider, model=model_name, effort=effort)

    # open_model owns key/model selection, timeout, no-retry client setup and
    # provider-specific settings, just like the production assistant.
    from app.ai.providers.registry import open_model

    started = time.perf_counter()
    try:
        async with open_model(selection) as (provider_model, model_settings):
            agent = Agent(
                provider_model,
                output_type=output_type,
                instructions=instructions,
                model_settings=model_settings,
                retries=1,
            )
            result = await agent.run(
                prompt,
                usage_limits=UsageLimits(request_limit=2, total_tokens_limit=250000),
                timeout=120,
            )
    except LiveError:
        raise
    except Exception:
        # SDK errors can carry prompts, response bodies or provider metadata.
        raise LiveError(f"{provider} could not complete this evaluation. Check its key, model and credits.") from None
    latency_ms = round((time.perf_counter() - started) * 1000, 3)
    usage = _reported_usage(result)
    cost = _reported_cost(result)

    if kind == "routing":
        output = result.output
        return EvalOutput(
            action=output.action.strip(),
            arguments={str(key)[:100]: value for key, value in list(output.arguments.items())[:20]},
            latency_ms=latency_ms,
            usage=usage,
            cost_usd=cost,
            provider=provider,
            model=model_name,
        )

    output = result.output
    return EvalOutput(
        resume=output.draft,
        memory=output.memory,
        latency_ms=latency_ms,
        usage=usage,
        cost_usd=cost,
        provider=provider,
        model=model_name,
    )
