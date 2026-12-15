from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.ai.streaming.chat import ChatRequest, stream
from app.models.assistant import Conversation, Turn
from app.services import assistant, chat_context, knowledge, resume_ai
from app.services.resume_limits import MAX_FILE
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
def threads(q: str = Query(default="", max_length=200), db: Session = Depends(get_db)):
    summaries = db.query(Turn.thread, func.min(Turn.id).label("first_id"),
                         func.max(Turn.id).label("last_id")).group_by(Turn.thread).subquery()
    title = func.coalesce(Conversation.title, func.substr(Turn.question, 1, 90))
    titles = db.query(Turn.thread, title, Conversation.pinned, Conversation.parent).join(
        summaries, Turn.id == summaries.c.first_id).outerjoin(Conversation, Conversation.id == Turn.thread)
    if q.strip():
        needle = q.strip()
        matches = db.query(Turn.thread).filter(or_(Turn.question.icontains(needle, autoescape=True),
                                                  Turn.answer.icontains(needle, autoescape=True))).correlate(None)
        titles = titles.filter(or_(title.icontains(needle, autoescape=True), Turn.thread.in_(matches)))
    titles = titles.order_by(func.coalesce(Conversation.pinned, False).desc(), summaries.c.last_id.desc())
    return {"streaming": True, "providers": resume_ai.providers(), "resumes": catalog(db), "threads": [
        {"id": thread, "title": label, "pinned": bool(pinned), "parent": parent}
        for thread, label, pinned, parent in titles]}


class Rename(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    pinned: bool | None = None


@router.patch("/threads/{thread}")
def update_thread(thread: UUID, data: Rename, db: Session = Depends(get_db)):
    key = str(thread)
    first = db.query(Turn).filter_by(thread=key).order_by(Turn.id).first()
    if not first:
        raise HTTPException(404, "Conversation not found.")
    meta = db.get(Conversation, key) or Conversation(id=key)
    if data.title is not None:
        meta.title = data.title.strip() or None
    if data.pinned is not None:
        meta.pinned = data.pinned
    db.add(meta)
    db.commit()
    return {"id": key, "title": meta.title or first.question[:90], "pinned": meta.pinned}


class Branch(BaseModel):
    turn_id: int = Field(gt=0)
    include: bool = True


@router.post("/threads/{thread}/fork")
def fork(thread: UUID, data: Branch, db: Session = Depends(get_db)):
    source = str(thread)
    target = db.query(Turn).filter_by(thread=source, id=data.turn_id).first()
    if not target:
        raise HTTPException(404, "Message not found.")
    rows = db.query(Turn).filter_by(thread=source).filter(
        Turn.id <= target.id if data.include else Turn.id < target.id).order_by(Turn.id).all()
    if not rows:
        return {"thread": None, "turns": []}
    key = str(uuid4())
    db.add(Conversation(id=key, title="Branch · " + rows[0].question[:90], parent=source))
    # Pending actions belong to the source thread. Only copy their text into a branch.
    copies = [Turn(thread=key, provider=t.provider, model=t.model, attachments=t.attachments, extra=t.extra,
                   question=t.question, answer=t.answer, state="answered" if t.state == "pending" else t.state,
                   proposal=None if t.state == "pending" else t.proposal)
              for t in rows if t.question or t.answer or t.state != "pending"]
    db.add_all(copies)
    db.commit()
    return {"thread": key, "turns": db.query(Turn).filter_by(thread=key).order_by(Turn.id).all()}


class EditDraft(BaseModel):
    cv: str = Field(min_length=15, max_length=40000)
    version: int = Field(gt=0)


@router.patch("/drafts/{id}")
def edit_draft(id: int, data: EditDraft, db: Session = Depends(get_db)):
    query = db.query(Turn).filter_by(id=id, version=data.version, state="pending")
    row = query.first()
    if not row or (row.proposal or {}).get("action") != "draft_resume":
        raise HTTPException(409, "Reopen the latest pending draft.")
    if len(data.cv.strip()) < 15:
        raise HTTPException(422, "Enter a longer draft.")
    changed = {**row.proposal, "values": {**row.proposal["values"], "cv": data.cv.strip()}}
    if not query.update({"proposal": changed, "version": Turn.version + 1}):
        raise HTTPException(409, "Reopen the latest pending draft.")
    db.commit()
    db.refresh(row)
    return row


@router.get("/mentions")
def mentions(q: str = Query(default="", max_length=200), db: Session = Depends(get_db)):
    return chat_context.mentions(db, q)


@router.post("/files")
def attach(file: UploadFile, provider: resume_ai.Provider | None = Form(None),
           model: str | None = Form(None), effort: str | None = Form(None)):
    content = file.file.read(MAX_FILE + 1)
    name = (file.filename or "Attachment")[:255]
    if len(content) > MAX_FILE:
        raise HTTPException(413, "Choose a file up to 10 MB.")
    if name.lower().endswith((".md", ".txt", ".csv")):
        try:
            text = content.decode("utf-8-sig").strip()
        except UnicodeError:
            raise HTTPException(422, "Choose a UTF-8 text file.") from None
        if not text or len(text) > 40000 or "\x00" in text:
            raise HTTPException(422, "Choose a text file of 1 to 40,000 characters.")
    else:
        from app.services.resume_files import read_resume

        scanned = read_resume(content, provider, model, effort)
        if "text" not in scanned:
            raise HTTPException(422, "This file needs a scan. Confirm the AI provider first.")
        text = scanned["text"]
    return {"name": name, "text": text}


@router.get("/threads/{thread}")
def history(thread: UUID, db: Session = Depends(get_db)):
    return db.query(Turn).filter_by(thread=str(thread)).order_by(Turn.id).all()


@router.delete("/threads/{thread}")
def forget(thread: UUID, db: Session = Depends(get_db)):
    count = db.query(Turn).filter_by(thread=str(thread)).delete()
    db.query(Conversation).filter_by(id=str(thread)).delete()
    db.query(Conversation).filter_by(parent=str(thread)).update({"parent": None})
    db.commit()
    return {"deleted": count}


@router.post("/stream")
def chat(data: ChatRequest, db: Session = Depends(get_db)):
    question = data.latest()
    if question.provider != "codex":
        resume_ai.selection(question.provider, question.model, question.effort)
    return StreamingResponse(stream(db, question), media_type="text/event-stream", headers={
        "x-vercel-ai-ui-message-stream": "v1", "Cache-Control": "no-store", "X-Accel-Buffering": "no",
    })


@router.post("/ask")
def ask(data: assistant.Question, db: Session = Depends(get_db)):
    return assistant.ask(db, data)


@router.post("/turns/{id}/{decision}")
def decide(id: int, decision: Literal["apply", "dismiss"], version: int | None = Query(None, gt=0),
           db: Session = Depends(get_db)):
    return assistant.decide(db, id, decision == "apply", version)
