"""Domain constants shared by the API, the CLI and the MCP server."""

from typing import Optional

WORK_MODES = ("remote", "hybrid", "onsite")
WORK_MODE_LABELS = {
    "remote": "Remote",
    "hybrid": "Hybrid",
    "onsite": "On-site",
}
# Portuguese aliases accepted from people and tools, plus a few common spellings.
WORK_MODE_ALIASES = {
    "remoto": "remote",
    "remote": "remote",
    "hibrido": "hybrid",
    "híbrido": "hybrid",
    "hybrid": "hybrid",
    "presencial": "onsite",
    "onsite": "onsite",
    "on-site": "onsite",
    "on site": "onsite",
}

STATUSES = ("saved", "active", "in_progress", "closed", "rejected", "offered")
DEFAULT_STATUS = "active"
# Saved jobs are a wish list before applying; they are excluded from pipeline
# metrics (response rate, stage distribution, platform ranking, heatmap).

STAGES = ("application", "screening", "interview", "assessment", "offer", "closed")
DEFAULT_STAGE = "application"

PAY_PERIODS = ("annual", "monthly", "hourly")

ACTION_STATUSES = ("open", "done", "cancelled")
DEFAULT_ACTION_STATUS = "open"
ACTION_STATUS_ALIASES = {
    "open": "open",
    "pending": "open",
    "aberta": "open",
    "aberto": "open",
    "done": "done",
    "completed": "done",
    "concluida": "done",
    "concluída": "done",
    "concluido": "done",
    "concluído": "done",
    "cancelled": "cancelled",
    "canceled": "cancelled",
    "cancelada": "cancelled",
    "cancelado": "cancelled",
}

ACTION_PRIORITIES = ("low", "medium", "high")
DEFAULT_ACTION_PRIORITY = "medium"
ACTION_PRIORITY_ALIASES = {
    "low": "low",
    "baixa": "low",
    "medium": "medium",
    "media": "medium",
    "média": "medium",
    "high": "high",
    "alta": "high",
}

DEFAULT_PLATFORM = "Direct"

MAX_RESUME_BYTES = 10 * 1024 * 1024
# Base64 expands by 4/3; allow the padding characters without decoding first.
MAX_RESUME_BASE64_CHARS = ((MAX_RESUME_BYTES + 2) // 3) * 4 + 4


def normalize_work_mode(value: Optional[str]) -> Optional[str]:
    """Return the canonical work mode, or None when empty.

    Raises ValueError for values outside the accepted set so Pydantic, the CLI
    and the MCP server all reject the same input.
    """
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    canonical = WORK_MODE_ALIASES.get(raw.lower())
    if canonical is None:
        accepted = ", ".join(WORK_MODES)
        raise ValueError(f"work_mode must be one of: {accepted}")
    return canonical


def normalize_status(value: str) -> str:
    """Return the canonical status or raise ValueError for unknown values."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("status is required")
    cleaned = value.strip().lower()
    if cleaned not in STATUSES:
        accepted = ", ".join(STATUSES)
        raise ValueError(f"status must be one of: {accepted}")
    return cleaned


def normalize_stage(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("stage is required")
    return value.strip().lower()


def normalize_action_status(value: str) -> str:
    """Return the canonical action status or raise ValueError."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("status is required")
    cleaned = value.strip().lower()
    canonical = ACTION_STATUS_ALIASES.get(cleaned)
    if canonical is None:
        accepted = ", ".join(ACTION_STATUSES)
        raise ValueError(f"status must be one of: {accepted}")
    return canonical


def normalize_action_priority(value: str) -> str:
    """Return the canonical action priority or raise ValueError."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("priority is required")
    cleaned = value.strip().lower()
    canonical = ACTION_PRIORITY_ALIASES.get(cleaned)
    if canonical is None:
        accepted = ", ".join(ACTION_PRIORITIES)
        raise ValueError(f"priority must be one of: {accepted}")
    return canonical
