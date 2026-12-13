"""Curated profile facts. Only explicitly shared rows may enter a model prompt."""
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.models.assistant import Memory
from app.services.application import normalize_search

Kind = Literal["achievement", "project", "background", "preference", "writing"]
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
    else:
        row = Memory(**data.model_dump(), source=source)
        db.add(row)
    db.flush()
    return row


def remove(db: Session, ref: Revision):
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
    def words(text):
        return {w.rstrip(".") for w in re.findall(r"[a-z0-9][a-z0-9+#.]{1,}", normalize_search(text))} - {
            "the", "and", "for", "with", "our", "you", "to", "of", "de", "para", "em", "com", "da", "do", "na",
        }

    terms = words(query)
    allowed = ["resume"] if resume else ["chat", "resume"]
    rows = db.query(Memory).filter(Memory.scope.in_(allowed)).order_by(Memory.updated_at.desc(), Memory.id.desc())
    ranked = sorted(rows, key=lambda row: (len(terms & words(row.text)), row.kind == "writing"), reverse=True)
    return ranked if resume else ranked[:8]


def evidence(db: Session, refs: list[Revision]):
    result = []
    for ref in refs:
        row = check_version(db, ref)
        if row.scope != "resume":
            raise HTTPException(409, "Only resume notes can be used in a rewrite.")
        result.append({"kind": row.kind, "text": row.text})
    return result
