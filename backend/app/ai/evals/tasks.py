"""Task functions under evaluation.

``offline_task`` is the deterministic baseline: it reuses the real, model-free
tailoring logic and a hand-written reference of the assistant's tool-routing
contract, so offline runs need no network or API keys.

``live_task`` is opt-in and calls real providers (see ``app.ai.evals.live``),
measuring latency, tokens and cost as it goes.
"""
from __future__ import annotations

import re
from typing import Any, Callable

from app.ai.evals.models import EvalInput, EvalOutput
from app.services.resume_analysis import extract, fold
from app.services.resume_draft import tailor


def route(question: str) -> tuple[str, dict[str, Any]]:
    """Deterministic reference for the assistant's tool-routing contract.

    Mirrors the action rules documented in ``app.services.assistant.SYSTEM``.
    It is used only for the offline baseline and to document the golden labels;
    live models are graded against the same fixed expectations.
    """
    question = (question or "").strip()
    if not question:
        return "", {}
    folded = fold(question)

    if re.search(r"\bsalva\b|\bsave\b", folded):
        role, company = _extract_role_company(question)
        args: dict[str, Any] = {}
        if role:
            args["role"] = role
        if company:
            args["company"] = company
        return "save_job", args
    if re.search(r"registr|enviei|record\b|sent\b|link", folded):
        return "link_resume", {}
    if re.search(r"metricas|metrics|\btaxa\b|\brate\b|resposta|response", folded):
        return "metrics", {}
    if re.search(r"curriculo|\bresume\b|melhor|\bcv\b|tailor", folded):
        return "draft_resume", {}
    if re.search(r"lembr|remember|anot", folded):
        return "remember", {}
    if re.search(r"procura|busca|\bsearch\b|encontra", folded):
        return "search", {}
    return "answer", {}


def _extract_role_company(question: str) -> tuple[str, str]:
    match = re.search(
        r"vaga de\s+([A-Za-zÀ-ÿ][\wÀ-ÿ .+-]*?)\s+na\s+([A-Za-zÀ-ÿ][\wÀ-ÿ .+-]*)",
        question,
        re.IGNORECASE,
    )
    if match:
        return match.group(1).strip(), match.group(2).strip()
    match = re.search(
        r"job for\s+([A-Za-z][\w .+-]*?)\s+at\s+([A-Za-z][\w .+-]*)",
        question,
        re.IGNORECASE,
    )
    if match:
        return match.group(1).strip(), match.group(2).strip()
    return "", ""


def _resume_notes(inputs: EvalInput) -> str:
    """Only notes explicitly shared for resumes may enter a draft.

    Private and chat-scoped notes are deliberately excluded, mirroring
    ``app.services.knowledge.relevant(..., resume=True)``.
    """
    return "\n".join(
        note.text
        for note in inputs.notes
        if note.scope == "resume"
        and note.kind in ("achievement", "project", "background")
    )


def offline_task(inputs: EvalInput) -> EvalOutput:
    """Production deterministic tailoring + routing reference, with no model."""
    resume = ""
    if inputs.profile.strip() and inputs.job.strip():
        terms = extract(inputs.job)
        resume = tailor(
            inputs.profile,
            terms,
            inputs.language,
            inputs.role,
            inputs.company,
            _resume_notes(inputs),
        )["draft"]
    action, arguments = route(inputs.question)
    return EvalOutput(resume=resume, action=action, arguments=arguments)


def copy_baseline_task(inputs: EvalInput) -> EvalOutput:
    """Simple-copy comparison strategy: preserve the source and route requests."""
    action, arguments = route(inputs.question)
    return EvalOutput(resume=inputs.profile, action=action, arguments=arguments)


def live_task(
    provider: str,
    model: str | None,
    effort: str | None,
    resume_variant: str,
    routing_variant: str,
) -> Callable[[EvalInput], Any]:
    """Build the opt-in live task that calls real providers with versioned prompts."""
    from app.ai.evals import live as live_mod
    from app.ai.evals import prompts

    def run(inputs: EvalInput) -> EvalOutput:
        return live_mod.run_case(
            inputs,
            provider=provider,
            model=model,
            effort=effort,
            resume_system=prompts.resolve("resume", resume_variant, inputs.language),
            routing_system=prompts.resolve("routing", routing_variant, inputs.language),
        )

    return run
