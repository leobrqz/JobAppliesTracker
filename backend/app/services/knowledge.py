"""Curated profile facts plus intelligent memory retrieval.

Only explicitly shared rows may enter a model prompt; private notes are never
embedded or sent to a provider. Semantic search is opt-in and always falls back
to the lexical ranking. Editing or deleting a note invalidates its cached
vector, and every write keeps the optimistic-concurrency ``version`` contract.
"""
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.ai.memory import embeddings, retrieval
from app.models.assistant import Memory
from app.services.application import normalize_search

Kind = Literal["achievement", "project", "background", "preference", "writing",
               "professional", "preferences", "historical"]
Scope = Literal["resume", "chat", "private"]


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, from_attributes=True)
    text: str = Field(min_length=1, max_length=2500)
    kind: Kind = "achievement"
    scope: Scope = "chat"


class Revision(BaseModel):
    id: int = Field(gt=0)
    version: int = Field(gt=0)


def check_version(db: Session, ref: Revision) -> Memory:
    row = db.get(Memory, ref.id, populate_existing=True)
    if not row or row.version != ref.version:
        raise HTTPException(409, "This note changed or was deleted. Refresh and try again.")
    return row


def all_notes(db: Session, query: str = ""):
    needle = normalize_search(query)
    return [r for r in db.query(Memory).order_by(Memory.updated_at.desc(), Memory.id.desc())
            if not needle or needle in normalize_search(r.text)]


def write(db: Session, data: Note, source: str, ref: Revision | None = None):
    if ref:
        count = db.query(Memory).filter_by(id=ref.id, version=ref.version).update(
            {**data.model_dump(), "version": ref.version + 1}, synchronize_session=False)
        if not count:
            raise HTTPException(409, "This note changed or was deleted. Refresh and try again.")
        row = db.get(Memory, ref.id, populate_existing=True)
        embeddings.invalidate(db, row.id)
    else:
        row = Memory(**data.model_dump(), source=source)
        db.add(row)
    db.flush()
    return row


def remove(db: Session, ref: Revision):
    embeddings.invalidate(db, ref.id)
    if not db.query(Memory).filter_by(id=ref.id, version=ref.version).delete():
        raise HTTPException(409, "This note changed or was deleted. Refresh and try again.")


def import_notes(db: Session, items: list[Note]):
    seen = {normalize_search(row.text) for row in all_notes(db)}
    added = []
    for note in items:
        key = normalize_search(note.text)
        if key not in seen:
            added.append(write(db, note, "import"))
            seen.add(key)
    return added


def relevant(db: Session, query: str, *, resume: bool):
    """Hybrid (lexical + opt-in semantic) retrieval for chat and the Studio.

    Returns ``Memory`` rows, all of them for resume context and the top eight
    for chat, exactly as before — the semantic layer only re-ranks when the
    user has opted in and a key is configured.
    """
    return retrieval.hybrid(db, query, resume=resume, limit=None if resume else 8)


def evidence(db: Session, refs: list[Revision]):
    result = []
    for ref in refs:
        row = check_version(db, ref)
        if row.scope != "resume":
            raise HTTPException(409, "Only resume notes can be used in a rewrite.")
        result.append({"kind": row.kind, "text": row.text})
    return result
