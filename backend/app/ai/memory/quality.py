"""Exact/near-duplicate and conflict detection over curated notes.

Every heuristic here is local and deterministic; nothing is sent to a
provider. Results are shown to the user for review and are never applied or
deleted automatically.
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.models.assistant import Memory
from app.services.application import normalize_search

MAX_NOTES = 1000
MAX_RESULTS = 50

_OPPOSITES = (
    ("remote", "onsite"),
    ("remote", "on-site"),
    ("hybrid", "onsite"),
    ("senior", "junior"),
    ("full-time", "part-time"),
    ("full time", "part time"),
    ("permanent", "contract"),
    ("increase", "decrease"),
    ("raise", "lower"),
    ("english", "portuguese"),
)


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", normalize_search(text)) if len(t) > 1}


def _serialize(row: Memory) -> dict:
    return {"id": row.id, "text": row.text, "kind": row.kind,
            "scope": row.scope, "version": row.version}


def duplicates(db: Session, *, threshold: float = 0.88) -> list[dict]:
    """Group notes whose normalized text is identical or near-identical."""
    rows = db.query(Memory).order_by(Memory.id).limit(MAX_NOTES).all()
    groups: list[list[Memory]] = []
    used: set[int] = set()
    for i, row in enumerate(rows):
        if row.id in used:
            continue
        a = _tokenize(row.text)
        key = normalize_search(row.text)
        group = [row]
        for other in rows[i + 1:]:
            if other.id in used:
                continue
            b = _tokenize(other.text)
            union = len(a | b)
            overlap = len(a & b) / union if union else 0.0
            other_key = normalize_search(other.text)
            contained = (key and other_key and (key in other_key or other_key in key))
            if overlap >= threshold or contained:
                group.append(other)
                used.add(other.id)
        if len(group) > 1:
            used.add(row.id)
            groups.append(group)
    return [{"notes": [_serialize(r) for r in group]} for group in groups[:MAX_RESULTS]]


def conflicts(db: Session) -> list[dict]:
    """Flag pairs of notes that describe the same subject but disagree."""
    rows = db.query(Memory).order_by(Memory.id).limit(MAX_NOTES).all()
    result: list[dict] = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            reason = _conflict(rows[i].text, rows[j].text)
            if reason:
                result.append({"notes": [_serialize(rows[i]), _serialize(rows[j])], "reason": reason})
            if len(result) >= MAX_RESULTS:
                return result
    return result


def _conflict(a: str, b: str) -> str | None:
    wa, wb = _tokenize(a), _tokenize(b)
    union = len(wa | wb)
    overlap = len(wa & wb) / union if union else 0.0
    if overlap < 0.5:
        return None
    for left, right in _OPPOSITES:
        left_tokens = set(left.split())
        right_tokens = set(right.split())
        if (left_tokens <= wa and right_tokens <= wb) or (right_tokens <= wa and left_tokens <= wb):
            return f"One note says “{left}” and the other “{right}”."
    numbers_a = re.findall(r"\d+(?:[.,]\d+)?", a)
    numbers_b = re.findall(r"\d+(?:[.,]\d+)?", b)
    if numbers_a and numbers_b and numbers_a != numbers_b:
        return "The notes state different figures for the same subject."
    return None
