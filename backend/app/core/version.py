"""Application version discovery shared by the API and the updater."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DEFAULT_VERSION = "0.3.0"


def _normalize(value: str) -> str:
    value = value.strip()
    return value[1:] if value[:1] in {"v", "V"} else value


def get_app_version() -> str:
    """Return the running version.

    The portable launcher passes ``JOBAPPLIES_APP_VERSION`` read from
    ``app/version.json``. When running frozen without it, read the same file
    next to the bundled backend; in development fall back to the repository
    package.json so tests and ``npm run dev`` stay in sync.
    """
    override = os.environ.get("JOBAPPLIES_APP_VERSION", "").strip()
    if override:
        return _normalize(override)

    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        # app/backend/jat-backend.exe -> app/version.json
        candidates.append(Path(sys.executable).resolve().parent.parent / "version.json")
    else:
        candidates.append(Path(__file__).resolve().parents[3] / "package.json")

    for candidate in candidates:
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        value = payload.get("version") if isinstance(payload, dict) else None
        if isinstance(value, str) and value.strip():
            return _normalize(value)
    return DEFAULT_VERSION
