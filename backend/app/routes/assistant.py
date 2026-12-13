from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.assistant import Turn
from app.services import assistant, knowledge, resume_ai
from app.services.resume_library import catalog

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class NewNote(knowledge.Note):
    source: Literal["manual", "studio"] = "manual"


class Import(BaseModel):
    notes: list[knowledge.Note] = Field(min_length=1, max_length=100)


@router.get("/notes")
def notes(db: Session = Depends(get_db)):
    return knowledge.all_notes(db)


@router.post("/notes")
def create(data: NewNote, db: Session = Depends(get_db)):
    row = knowledge.write(db, knowledge.Note(**data.model_dump(exclude={"source"})), data.source)
    db.commit()
    db.refresh(row)
    return row


@router.post("/import")
def import_batch(data: Import, db: Session = Depends(get_db)):
    rows = knowledge.import_notes(db, data.notes)
    db.commit()
    return {"added": len(rows)}


@router.put("/notes/{id}")
def edit(id: int, data: knowledge.Note, version: int = Query(gt=0), db: Session = Depends(get_db)):
    row = knowledge.write(db, data, "manual", knowledge.Revision(id=id, version=version))
    db.commit()
    db.refresh(row)
    return row


@router.delete("/notes/{id}")
def delete(id: int, version: int = Query(gt=0), db: Session = Depends(get_db)):
    knowledge.remove(db, knowledge.Revision(id=id, version=version))
    db.commit()
    return {"deleted": id}


@router.get("/threads")
def threads(db: Session = Depends(get_db)):
    summaries = db.query(Turn.thread, func.min(Turn.id).label("first_id"),
                         func.max(Turn.id).label("last_id")).group_by(Turn.thread).subquery()
    titles = db.query(Turn.thread, func.substr(Turn.question, 1, 90)).join(
        summaries, Turn.id == summaries.c.first_id).order_by(summaries.c.last_id.desc())
    return {"providers": resume_ai.providers(), "resumes": catalog(db), "threads": [
        {"id": thread, "title": title} for thread, title in titles]}


@router.get("/threads/{thread}")
def history(thread: UUID, db: Session = Depends(get_db)):
    return db.query(Turn).filter_by(thread=str(thread)).order_by(Turn.id).all()


@router.delete("/threads/{thread}")
def forget(thread: UUID, db: Session = Depends(get_db)):
    count = db.query(Turn).filter_by(thread=str(thread)).delete()
    db.commit()
    return {"deleted": count}


@router.post("/ask")
def ask(data: assistant.Question, db: Session = Depends(get_db)):
    return assistant.ask(db, data)


@router.post("/turns/{id}/{decision}")
def decide(id: int, decision: Literal["apply", "dismiss"], db: Session = Depends(get_db)):
    return assistant.decide(db, id, decision == "apply")
