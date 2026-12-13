"""Hybrid (lexical + semantic) retrieval shared by chat and the resume Studio.

Lexical ranking always runs. When the user has opted into semantic search
(persisted in ``memory_preference``) and cached vectors exist, a consented
query embedding boosts matching notes. If the provider is unavailable the
result silently falls back to the lexical ranking.
"""
from __future__ import annotations

import re
from typing import Literal

from fastapi import HTTPException
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.ai.memory import embeddings
from app.models.assistant import Memory
from app.models.memory_index import MemoryPreference
from app.services.application import normalize_search

SEMANTIC_KEY = "semantic_search"

_STOP = {"the", "and", "for", "with", "our", "you", "to", "of", "de", "para", "em",
         "com", "da", "do", "na"}


def words(text: str) -> set[str]:
    return {w.rstrip(".") for w in re.findall(r"[a-z0-9][a-z0-9+#.]{1,}", normalize_search(text))} - _STOP


def lexical(db: Session, query: str, *, resume: bool) -> list[Memory]:
    terms = words(query)
    allowed = ["resume"] if resume else ["chat", "resume"]
    rows = db.query(Memory).filter(Memory.scope.in_(allowed)).order_by(
        Memory.updated_at.desc(), Memory.id.desc())
    return sorted(rows, key=lambda row: (len(terms & words(row.text)), row.kind == "writing"),
                  reverse=True)


def semantic_enabled(db: Session) -> bool:
    if not embeddings.configured():
        return False
    try:
        row = db.get(MemoryPreference, SEMANTIC_KEY)
    except (OperationalError, ProgrammingError):
        return False
    return bool(row and row.value == "1")


def set_semantic(db: Session, enabled: bool) -> bool:
    if enabled and not embeddings.configured():
        raise HTTPException(422, "Configure OPENAI_API_KEY in backend/.env before enabling semantic search.")
    try:
        row = db.get(MemoryPreference, SEMANTIC_KEY)
    except (OperationalError, ProgrammingError):
        row = None
    value = "1" if enabled else "0"
    if row is None:
        db.add(MemoryPreference(key=SEMANTIC_KEY, value=value))
    else:
        row.value = value
    db.flush()
    return enabled


def hybrid(db: Session, query: str, *, resume: bool, limit: int | None = None,
           semantic: bool | None = None) -> list[Memory]:
    """Rank notes lexically, then boost by cached semantic similarity when
    enabled and consented. Always returns ``Memory`` rows (never private)."""
    ranked = lexical(db, query, resume=resume)
    if semantic is None:
        semantic = semantic_enabled(db)
    if semantic and ranked and embeddings.indexed_count(db):
        try:
            query_vector = embeddings.embed([query])[0]
            vectors = embeddings.vectors_for(db, [row.id for row in ranked])
            if vectors:
                terms = words(query)

                def score(row: Memory) -> tuple:
                    vector = vectors.get(row.id)
                    similarity = embeddings.cosine(query_vector, vector) if vector else 0.0
                    return (similarity + 0.25 * len(terms & words(row.text)),
                            row.kind == "writing")

                ranked = sorted(ranked, key=score, reverse=True)
        except HTTPException:
            pass  # Graceful lexical fallback when the provider is unavailable.
    return ranked if limit is None else ranked[:limit]
