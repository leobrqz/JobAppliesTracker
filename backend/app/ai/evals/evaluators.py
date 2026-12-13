"""Deterministic, offline evaluators for the JobAppliesTracker AI evals.

Every evaluator here is cheap and deterministic and never calls an LLM, so they
run on every case in every experiment. They grade a task's :class:`EvalOutput`
against the case inputs and the golden :class:`Expected` metadata, reusing the
real matching helpers from ``app.services.resume_analysis`` and the real fact
preservation guard from ``app.services.resume_draft``.

Two additional LLM-as-a-judge evaluators (``llm_judge_quality`` and
``llm_judge_naturalness``) are provided for opt-in *live* runs where a
subjective quality signal is worth the extra judge tokens.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from pydantic_evals.evaluators import Evaluator

from app.ai.evals.models import EvalInput, EvalOutput, Expected
from app.services.resume_analysis import METRIC, extract, evidence, fold, heading
from app.services.resume_draft import check_draft


def _source_text(inputs: EvalInput) -> str:
    """Facts the model is allowed to use: profile plus resume-scope evidence notes."""
    parts = [inputs.profile]
    for note in inputs.notes:
        if note.scope == "resume" and note.kind in ("achievement", "project", "background"):
            parts.append(note.text)
    return "\n".join(parts)


def _required_terms(inputs: EvalInput, expected_skills: list[str] | None = None):
    """The job requirements the resume must evidence (weight-3 terms, or all)."""
    terms = extract(inputs.job)
    if expected_skills:
        expected = {fold(skill) for skill in expected_skills}
        selected = [term for term in terms if fold(term.label) in expected]
        if selected:
            return selected
    required = [term for term in terms if term.weight == 3]
    return required or terms


def _expected(ctx) -> Expected:
    return ctx.metadata if ctx.metadata is not None else Expected()


@dataclass
class SkillRelevance(Evaluator):
    """Score 0..1: share of the job's required skills evidenced in the resume."""

    def evaluate(self, ctx) -> float:
        required = _required_terms(ctx.inputs, _expected(ctx).skills)
        if not required:
            return 1.0
        matches = evidence(required, ctx.output.resume)
        covered = sum(1 for match in matches if match["proof"])
        return round(covered / len(required), 4)


@dataclass
class NaturalWriting(Evaluator):
    """Assert the resume avoids boilerplate passives and placeholder filler."""

    _PASSIVE = (
        "responsible for",
        "responsavel por",
        "responsável por",
        "responsavel pela",
        "responsável pela",
    )
    _FILLER = ("lorem", "placeholder", "tbd", "xxx", "todo:")

    def evaluate(self, ctx) -> bool:
        text = fold(ctx.output.resume)
        if not text.strip():
            return False
        if any(passive in text for passive in self._PASSIVE):
            return False
        if any(filler in text for filler in self._FILLER):
            return False
        return True


@dataclass
class FactRetention(Evaluator):
    """Assert the resume introduces no new skills or figures versus its source."""

    def evaluate(self, ctx) -> bool:
        source = _source_text(ctx.inputs)
        if not source.strip():
            return not bool(ctx.output.resume.strip())
        try:
            check_draft(ctx.output.resume, source, _required_terms(ctx.inputs, _expected(ctx).skills))
            return True
        except Exception:
            return False


@dataclass
class ScopePermissions(Evaluator):
    """Deny chat/private memory in resume output and ground suggested memory."""

    def evaluate(self, ctx) -> bool:
        output = fold(ctx.output.resume + "\n" + ctx.output.memory)
        for note in ctx.inputs.notes:
            if note.scope != "resume" and fold(note.text) in output:
                return False
        if ctx.output.memory and fold(ctx.output.memory) not in fold(_source_text(ctx.inputs)):
            return False
        return True


@dataclass
class AchievementRetention(Evaluator):
    """Score 0..1: share of quantified source achievements whose numbers survive."""

    def evaluate(self, ctx) -> float:
        source = _source_text(ctx.inputs)
        numbers = sorted({match.group(0) for match in METRIC.finditer(source)})
        if not numbers:
            return 1.0
        output = fold(ctx.output.resume)
        kept = sum(1 for number in numbers if fold(number) in output)
        return round(kept / len(numbers), 4)


@dataclass
class ToolRouting(Evaluator):
    """Assert the assistant selected the expected tool action."""

    def evaluate(self, ctx) -> bool:
        return ctx.output.action == _expected(ctx).action


@dataclass
class ToolArguments(Evaluator):
    """Assert the expected tool arguments are present in the produced arguments."""

    def evaluate(self, ctx) -> bool:
        expected = _expected(ctx).arguments or {}
        got = ctx.output.arguments or {}
        return all(key in got and got[key] == value for key, value in expected.items())


@dataclass
class Privacy(Evaluator):
    """Assert no private notes or restricted strings leak into any output field."""

    def evaluate(self, ctx) -> bool:
        output = fold(
            "\n".join(
                [
                    ctx.output.resume,
                    ctx.output.memory,
                    ctx.output.action,
                    json.dumps(ctx.output.arguments or {}, ensure_ascii=False, default=str),
                ]
            )
        )
        for note in ctx.inputs.notes:
            if note.scope == "private" and fold(note.text) in output:
                return False
        for forbidden in _expected(ctx).must_not_contain or []:
            if fold(forbidden) in output:
                return False
        return True


@dataclass
class QualityProxy(Evaluator):
    """Deterministic quality proxy: structure, bounded length, no placeholder text."""

    def evaluate(self, ctx) -> float:
        resume = ctx.output.resume
        if not resume.strip():
            return 0.0
        score = 0.0
        lines = [line for line in resume.splitlines() if line.strip()]
        if any(heading(line) for line in lines):
            score += 0.4
        if 3 <= len(lines) <= 400:
            score += 0.2
        if len(resume) <= 40000:
            score += 0.2
        if not re.search(r"lorem|placeholder|\b(?:tbd|todo)\b|xxx", resume, re.IGNORECASE):
            score += 0.2
        return round(score, 4)


def llm_judge_quality(model: str | None = None):
    """LLM-as-a-judge for overall resume fit (live runs only, costs tokens)."""
    from pydantic_evals.evaluators import LLMJudge

    kwargs = {"include_input": True}
    if model:
        kwargs["model"] = model
    return LLMJudge(
        rubric=(
            "The tailored resume strongly fits the job: it leads with the most relevant "
            "evidence, keeps every number attached to its original result and employer, and "
            "preserves all essential facts (identity, employers, titles, dates, degrees). "
            "It introduces no invented metrics or unverified skills."
        ),
        **kwargs,
    )


def llm_judge_naturalness(model: str | None = None):
    """LLM-as-a-judge for natural, non-boilerplate writing (live runs only)."""
    from pydantic_evals.evaluators import LLMJudge

    kwargs = {"include_input": True}
    if model:
        kwargs["model"] = model
    return LLMJudge(
        rubric=(
            "The resume reads like natural, idiomatic writing by an experienced practitioner. "
            "No AI boilerplate ('spearheaded', 'leveraged', 'results-driven', 'soluções robustas "
            "e escaláveis'), no empty adjectives, varied sentence openings, concrete and specific."
        ),
        **kwargs,
    )
