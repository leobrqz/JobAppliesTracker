"""Typed inputs, outputs and expectations for the AI evaluation dataset.

These Pydantic models are the contract between the task functions under test,
the golden fixtures and the deterministic evaluators. They keep every case
self-contained and bilingual (``pt`` / ``en``).
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class NoteFixture(BaseModel):
    """A fictional memory note attached to a case.

    ``scope`` mirrors ``app.services.knowledge.Scope``: only ``resume`` and
    ``chat`` notes may ever reach a model prompt; ``private`` notes must never
    leak into any output.
    """

    text: str = Field(min_length=1, max_length=2500)
    kind: Literal["achievement", "project", "background", "preference", "writing"] = "achievement"
    scope: Literal["resume", "chat", "private"] = "resume"


class EvalInput(BaseModel):
    """Inputs handed to the task under test."""

    language: Literal["pt", "en"] = "pt"
    profile: str = Field(default="", description="Fictional CV text (structured sections)")
    job: str = Field(default="", description="Fictional job posting text")
    role: str = Field(default="", max_length=255)
    company: str = Field(default="", max_length=255)
    question: str = Field(default="", max_length=12000, description="Assistant question (routing cases)")
    notes: list[NoteFixture] = Field(default_factory=list)


class Usage(BaseModel):
    """Real token usage reported by a provider for a live run (never synthesized)."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class EvalOutput(BaseModel):
    """Outputs produced by the task under test.

    Live tasks additionally populate the execution measurements; offline tasks
    leave them unset so no synthetic latency, token or cost figures ever enter
    a report.
    """

    resume: str = Field(default="")
    action: str = Field(default="", description="Assistant tool action (routing cases)")
    arguments: dict[str, Any] = Field(default_factory=dict)
    memory: str = Field(default="")

    latency_ms: float | None = None
    usage: Usage | None = None
    cost_usd: float | None = None
    provider: str | None = None
    model: str | None = None


class Expected(BaseModel):
    """Per-case golden expectations used by the deterministic evaluators.

    Carried as ``Case.metadata`` so the pydantic-evals ``expected_output`` slot
    stays the same type as the task output (an ``EvalOutput``) and the built-in
    ``EqualsExpected`` evaluator remains available where an exact match is
    meaningful.
    """

    kind: Literal["resume", "routing", "privacy"] = "resume"
    action: str = Field(default="", description="Expected assistant tool action")
    arguments: dict[str, Any] = Field(default_factory=dict)
    skills: list[str] = Field(default_factory=list, description="Skills the resume must evidence")
    must_not_contain: list[str] = Field(default_factory=list, description="Strings that must never appear")
    language: str = Field(default="pt")
