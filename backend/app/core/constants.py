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

STATUSES = ("active", "in_progress", "closed", "rejected", "offered")
DEFAULT_STATUS = "active"

STAGES = ("application", "screening", "interview", "assessment", "offer", "closed")
DEFAULT_STAGE = "application"

PAY_PERIODS = ("annual", "monthly", "hourly")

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
    return value.strip().lower()


def normalize_stage(value: str) -> str:
    return value.strip().lower()
