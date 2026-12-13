"""Small helpers shared by the CLI command modules."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2


def write_json(payload: object) -> None:
    """Stream an explicit --json export to the caller, separate from diagnostics."""
    json.dump(payload, sys.stdout, ensure_ascii=False, default=str)
    sys.stdout.write("\n")


def fail(message: str, *, as_json: bool = False, code: int = EXIT_ERROR) -> int:
    if as_json:
        print(json.dumps({"ok": False, "error": message}, ensure_ascii=False))
    else:
        print(f"error: {message}", file=sys.stderr)
    return code


def print_table(headers: list[str], rows: list[list[object]]) -> None:
    if not rows:
        print("(no records)")
        return
    matrix = [[("" if cell is None else str(cell)) for cell in row] for row in rows]
    widths = [len(header) for header in headers]
    for row in matrix:
        widths = [max(width, len(cell)) for width, cell in zip(widths, row)]
    print("  ".join(header.ljust(width) for header, width in zip(headers, widths)).rstrip())
    print("  ".join("-" * width for width in widths))
    for row in matrix:
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise ValueError(f"invalid date '{value}': use YYYY-MM-DD")


def parse_datetime(value: str | None, *, fallback: datetime | None = None) -> datetime | None:
    if not value:
        return fallback
    text = value.strip()
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        parsed = parse_date(text)
        if parsed is not None:
            return datetime.combine(parsed, datetime.min.time())
        raise ValueError(f"invalid date '{value}': use YYYY-MM-DD or ISO 8601")


def optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
