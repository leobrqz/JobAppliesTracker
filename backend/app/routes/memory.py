"""Intelligent knowledge memory API.

Full-featured memory management used by the Knowledge page: note CRUD, opt-in
semantic indexing, hybrid search, duplicate/conflict review and reviewable
suggestions. Shares the same service rules as the assistant's note endpoints.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.ai.memory import embeddings, quality, retrieval, suggest
from app.core.database import get_db
from app.models.assistant import Memory
from app.models.memory_index import MemorySuggestion
from app.services import knowledge

router = APIRouter(prefix="/api/memory", tags=["memory"])


class NewNote(knowledge.Note):
    source: Literal["manual"] = "manual"


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    semantic: bool


class Accept(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: knowledge.Kind | None = None
    scope: knowledge.Scope = "chat"


def _note(row: Memory, indexed: set[int]) -> dict:
    return {
        "id": row.id,
        "text": row.text,
        "kind": row.kind,
        "scope": row.scope,
        "source": row.source,
        "version": row.version,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "indexed": row.id in indexed,
    }


def _suggestion(row: MemorySuggestion) -> dict:
    return {
        "id": row.id,
        "text": row.text,
        "kind": row.kind,
        "scope": row.scope,
        "origin": row.origin,
        "origin_type": row.origin_type,
        "status": row.status,
    }


@router.get("/status")
def status(db: Session = Depends(get_db)):
    return {
        "configured": embeddings.configured(),
        "semantic": retrieval.semantic_enabled(db),
        "indexed": embeddings.indexed_count(db),
        "model": embeddings.EMBEDDING_MODEL,
    }


@router.get("/notes")
def notes(q: str = "", kind: str | None = None, db: Session = Depends(get_db)):
    rows = knowledge.all_notes(db, q)
    if kind:
        rows = [r for r in rows if r.kind == kind]
    indexed = embeddings.indexed_ids(db)
    return [_note(r, indexed) for r in rows]


@router.post("/notes", status_code=201)
def create(data: NewNote, db: Session = Depends(get_db)):
    row = knowledge.write(db, knowledge.Note(**data.model_dump(exclude={"source"})), data.source)
    db.commit()
    db.refresh(row)
    return _note(row, embeddings.indexed_ids(db))


@router.put("/notes/{note_id}")
def edit(note_id: int, data: knowledge.Note, version: int = Query(gt=0),
         db: Session = Depends(get_db)):
    row = knowledge.write(db, data, "manual", knowledge.Revision(id=note_id, version=version))
    db.commit()
    db.refresh(row)
    return _note(row, embeddings.indexed_ids(db))


@router.delete("/notes/{note_id}")
def delete(note_id: int, version: int = Query(gt=0), db: Session = Depends(get_db)):
    knowledge.remove(db, knowledge.Revision(id=note_id, version=version))
    db.commit()
    return {"deleted": note_id}


@router.post("/notes/{note_id}/index")
def index_note(note_id: int, db: Session = Depends(get_db)):
    row = db.get(Memory, note_id, populate_existing=True)
    if row is None:
        raise HTTPException(404, "Note not found.")
    if row.scope == "private":
        raise HTTPException(409, "Private notes are never shared or indexed.")
    vector = embeddings.embed([row.text])[0]
    embeddings.store(db, row.id, row.text, row.version, vector)
    db.commit()
    return {"id": row.id, "indexed": True, "model": embeddings.EMBEDDING_MODEL}


@router.delete("/notes/{note_id}/index")
def clear_index(note_id: int, db: Session = Depends(get_db)):
    embeddings.invalidate(db, note_id)
    db.commit()
    return {"id": note_id, "indexed": False}


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=500), resume: bool = False,
           semantic: bool = False, db: Session = Depends(get_db)):
    used = semantic and retrieval.semantic_enabled(db)
    rows = retrieval.hybrid(db, q, resume=resume, semantic=semantic, limit=50)
    indexed = embeddings.indexed_ids(db)
    return {"semantic": used, "items": [_note(r, indexed) for r in rows]}


@router.put("/preferences")
def preferences(data: Preferences, db: Session = Depends(get_db)):
    retrieval.set_semantic(db, data.semantic)
    db.commit()
    return {"semantic": data.semantic}


@router.get("/suggestions")
def suggestions(db: Session = Depends(get_db)):
    rows = suggest.generate(db)
    db.commit()
    return [_suggestion(r) for r in rows]


@router.post("/suggestions/{suggestion_id}/accept", status_code=201)
def accept(suggestion_id: int, data: Accept, db: Session = Depends(get_db)):
    row = db.get(MemorySuggestion, suggestion_id, populate_existing=True)
    if row is None or row.status != "pending":
        raise HTTPException(409, "This suggestion is no longer available.")
    kind = data.kind or row.kind
    note = knowledge.write(db, knowledge.Note(text=row.text, kind=kind, scope=data.scope), "suggestion")
    row.status = "accepted"
    row.memory_id = note.id
    db.commit()
    db.refresh(note)
    return _note(note, embeddings.indexed_ids(db))


@router.post("/suggestions/{suggestion_id}/dismiss")
def dismiss(suggestion_id: int, db: Session = Depends(get_db)):
    row = db.get(MemorySuggestion, suggestion_id, populate_existing=True)
    if row is None:
        raise HTTPException(404, "Suggestion not found.")
    row.status = "dismissed"
    db.commit()
    return {"id": row.id, "status": "dismissed"}


@router.get("/duplicates")
def duplicates(db: Session = Depends(get_db)):
    return quality.duplicates(db)


@router.get("/conflicts")
def conflicts(db: Session = Depends(get_db)):
    return quality.conflicts(db)
