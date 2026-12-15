"""Opt-in OpenAI embeddings for knowledge memory.

Note text leaves the machine only when the user opts a specific note into
indexing, and query text only when the user opts into semantic search. Vectors
are cached in SQLite (``memory_index``) and never re-embedded without consent.
Every call degrades gracefully to lexical search when no key is configured or
the provider is unreachable.
"""
from __future__ import annotations

import json
import math

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.memory_index import MemoryIndex

EMBEDDING_MODEL = "text-embedding-3-small"
MAX_INDEX_CHARS = 8000


def configured() -> bool:
    """True when an OpenAI key is present and looks usable."""
    key = settings.OPENAI_API_KEY.get_secret_value().strip()
    return bool(key) and key.isascii() and key.isprintable() and not any(c.isspace() for c in key)


def embed(texts: list[str]) -> list[list[float]]:
    """Embed already-consented texts. Never retries a potentially billed call."""
    if not texts:
        return []
    if not configured():
        raise HTTPException(422, "Configure OPENAI_API_KEY in backend/.env to enable semantic search.")
    if any(not text or len(text) > MAX_INDEX_CHARS for text in texts):
        raise HTTPException(422, f"Each text must be between 1 and {MAX_INDEX_CHARS} characters to index.")
    import httpx

    key = settings.OPENAI_API_KEY.get_secret_value().strip()
    url = "https://api.openai.com/v1/embeddings"
    headers = {"Authorization": f"Bearer {key}"}
    body = {"model": EMBEDDING_MODEL, "input": texts}
    try:
        response = httpx.post(url, headers=headers, json=body, timeout=60,
                              follow_redirects=False, trust_env=False)
    except httpx.TimeoutException:
        raise HTTPException(504, "OpenAI timed out generating embeddings.") from None
    except httpx.HTTPError:
        raise HTTPException(503, "Could not reach OpenAI to generate embeddings.") from None
    if response.status_code in (401, 403):
        raise HTTPException(502, "Check your OPENAI_API_KEY and model access.")
    if response.status_code in (402, 429):
        raise HTTPException(429, "Check your OpenAI credits and rate limits.")
    if not response.is_success:
        raise HTTPException(502, "OpenAI could not complete the embedding request.")
    try:
        data = response.json()["data"]
        data.sort(key=lambda item: item["index"])
        vectors = [item["embedding"] for item in data]
        if len(vectors) != len(texts) or any(not isinstance(v, list) or not v for v in vectors):
            raise ValueError()
        return [[float(x) for x in vector] for vector in vectors]
    except (TypeError, KeyError, ValueError, json.JSONDecodeError):
        raise HTTPException(502, "OpenAI returned an incomplete embedding response.") from None


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if not norm_a or not norm_b:
        return 0.0
    return dot / (norm_a * norm_b)


def cached(db: Session, memory_id: int) -> MemoryIndex | None:
    try:
        return db.query(MemoryIndex).filter_by(memory_id=memory_id).first()
    except (OperationalError, ProgrammingError):
        return None


def store(db: Session, memory_id: int, text: str, version: int, vector: list[float]) -> MemoryIndex:
    payload = json.dumps(vector, separators=(",", ":"))
    row = cached(db, memory_id)
    if row is None:
        row = MemoryIndex(memory_id=memory_id, text=text, version=version,
                          model=EMBEDDING_MODEL, vector=payload)
        db.add(row)
    else:
        row.text = text
        row.version = version
        row.model = EMBEDDING_MODEL
        row.vector = payload
    db.flush()
    return row


def invalidate(db: Session, memory_id: int) -> None:
    try:
        db.query(MemoryIndex).filter_by(memory_id=memory_id).delete(synchronize_session=False)
    except (OperationalError, ProgrammingError):
        pass


def indexed_count(db: Session) -> int:
    try:
        return int(db.query(func.count(MemoryIndex.id)).scalar() or 0)
    except (OperationalError, ProgrammingError):
        return 0


def indexed_ids(db: Session) -> set[int]:
    try:
        return {row.memory_id for row in db.query(MemoryIndex.memory_id).all()}
    except (OperationalError, ProgrammingError):
        return set()


def vectors_for(db: Session, memory_ids: list[int]) -> dict[int, list[float]]:
    if not memory_ids:
        return {}
    try:
        rows = db.query(MemoryIndex).filter(MemoryIndex.memory_id.in_(memory_ids)).all()
    except (OperationalError, ProgrammingError):
        return {}
    result: dict[int, list[float]] = {}
    for row in rows:
        try:
            vector = json.loads(row.vector)
            if isinstance(vector, list) and vector:
                result[row.memory_id] = [float(x) for x in vector]
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
    return result
