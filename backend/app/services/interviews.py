"""Interview coaching services: persistence, generation and read-only history.

Every generation action delegates to the interview agent, which uses a real
provider when credentials exist and falls back to deterministic offline content
otherwise. Profile contacts and private notes are never included.
"""
from typing import Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, PositiveInt
from sqlalchemy.orm import Session

from app.ai.agents import interview as agent
from app.models.application import Application
from app.models.interview import InterviewAnswer, InterviewQuestion, InterviewSession
from app.services import resume_ai
from app.services.resume_draft import profile_text

Kind = Literal["technical", "behavioral", "mixed"]
Mode = Literal["practice", "actual"]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CreateSession(_Input):
    application_id: PositiveInt | None = None
    kind: Kind = "technical"
    mode: Mode = "practice"


class GenerateQuestions(_Input):
    count: int = Field(default=5, ge=1, le=8)
    provider: str = Field(default="offline", min_length=1, max_length=16)
    model: str | None = Field(default=None, max_length=160)
    effort: str | None = Field(default=None, max_length=32)


class AnswerQuestion(_Input):
    question_id: PositiveInt
    answer: str = Field(min_length=1, max_length=12000)
    provider: str = Field(default="offline", min_length=1, max_length=16)
    model: str | None = Field(default=None, max_length=160)
    effort: str | None = Field(default=None, max_length=32)


class LogQuestion(_Input):
    kind: Literal["technical", "behavioral"] = "technical"
    topic: str = Field(default="", max_length=120)
    question: str = Field(min_length=1, max_length=2000)
    answer: str | None = Field(default=None, max_length=12000)
    feedback: str | None = Field(default=None, max_length=8000)
    score: int | None = Field(default=None, ge=1, le=5)


class PrepareStar(_Input):
    question: str = Field(min_length=1, max_length=2000)
    provider: str = Field(default="offline", min_length=1, max_length=16)
    model: str | None = Field(default=None, max_length=160)
    effort: str | None = Field(default=None, max_length=32)


class SalaryAdvice(_Input):
    application_id: PositiveInt | None = None
    role: str = Field(default="", max_length=255)
    company: str = Field(default="", max_length=255)
    offer: str = Field(default="", max_length=4000)
    provider: str = Field(default="offline", min_length=1, max_length=16)
    model: str | None = Field(default=None, max_length=160)
    effort: str | None = Field(default=None, max_length=32)


class FollowUp(_Input):
    application_id: PositiveInt | None = None
    role: str = Field(default="", max_length=255)
    company: str = Field(default="", max_length=255)
    kind: Literal["thank_you", "check_in"] = "thank_you"
    provider: str = Field(default="offline", min_length=1, max_length=16)
    model: str | None = Field(default=None, max_length=160)
    effort: str | None = Field(default=None, max_length=32)


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------

def _iso(value) -> str | None:
    return value.isoformat() if value else None


def serialize_answer(answer: InterviewAnswer | None) -> dict | None:
    if answer is None:
        return None
    return {"id": answer.id, "answer": answer.answer, "feedback": answer.feedback,
            "score": answer.score, "updated_at": _iso(answer.updated_at)}


def serialize_question(question: InterviewQuestion) -> dict:
    return {"id": question.id, "kind": question.kind, "topic": question.topic,
            "question": question.question, "guidance": question.guidance,
            "source": question.source, "answer": serialize_answer(question.answer)}


def serialize_session(session: InterviewSession, *, questions: bool = False) -> dict:
    out = {"id": session.id, "application_id": session.application_id, "role": session.role,
           "company": session.company, "kind": session.kind, "mode": session.mode,
           "status": session.status, "created_at": _iso(session.created_at),
           "updated_at": _iso(session.updated_at), "question_count": len(session.questions)}
    if questions:
        out["questions"] = [serialize_question(q) for q in session.questions]
    return out


# ---------------------------------------------------------------------------
# Read-only history for the chat assistant
# ---------------------------------------------------------------------------

def history(db: Session, job_id: Optional[int] = None) -> list[dict]:
    """Read-only summary of interview questions and answers for the assistant."""
    query = db.query(InterviewQuestion).join(InterviewSession)
    if job_id:
        query = query.filter(InterviewSession.application_id == job_id)
    rows = query.order_by(InterviewQuestion.id.desc()).limit(200).all()
    return [{
        "id": q.id,
        "role": q.session.role,
        "company": q.session.company,
        "kind": q.kind,
        "mode": q.session.mode,
        "topic": q.topic,
        "question": q.question[:600],
        "answer": (q.answer.answer[:600] if q.answer else None),
        "score": q.answer.score if q.answer else None,
        "created_at": _iso(q.created_at),
    } for q in rows]


# ---------------------------------------------------------------------------
# Workspace, sessions
# ---------------------------------------------------------------------------

def providers() -> list[dict]:
    return [{"id": "offline", "model": "Offline question bank"}, *resume_ai.providers()]


def jobs(db: Session, *, include_descriptions: bool = True) -> list[dict]:
    if include_descriptions:
        rows = db.query(Application).filter(Application.archived_at.is_(None)) \
            .order_by(Application.applied_at.desc(), Application.id.desc()).all()
        return [{"id": a.id, "role": a.job_title, "company": a.company or "",
                 "description": (a.job_description or "")[:2000]} for a in rows]
    rows = db.query(Application.id, Application.job_title, Application.company).filter(
        Application.archived_at.is_(None)
    ).order_by(Application.applied_at.desc(), Application.id.desc()).all()
    return [{"id": row_id, "role": title, "company": company or ""}
            for row_id, title, company in rows]


def workspace(db: Session, *, include_descriptions: bool = True) -> dict:
    return {"providers": providers(), "jobs": jobs(db, include_descriptions=include_descriptions),
            "sessions": list_sessions(db)}


def list_sessions(db: Session) -> list[dict]:
    rows = db.query(InterviewSession).order_by(InterviewSession.id.desc()).all()
    return [serialize_session(s) for s in rows]


def get_session(db: Session, session_id: int) -> InterviewSession:
    session = db.get(InterviewSession, session_id, populate_existing=True)
    if session is None:
        raise HTTPException(404, "Interview no longer exists.")
    return session


def create_session(db: Session, data: CreateSession) -> InterviewSession:
    role, company = "", ""
    if data.application_id:
        application = db.get(Application, data.application_id, populate_existing=True)
        if application is None or application.archived_at is not None:
            raise HTTPException(409, "Choose an available job.")
        role, company = application.job_title, application.company or ""
    session = InterviewSession(application_id=data.application_id, role=role, company=company,
                               kind=data.kind, mode=data.mode)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def delete_session(db: Session, session_id: int) -> bool:
    session = get_session(db, session_id)
    db.delete(session)
    db.commit()
    return True


def _profile(db: Session) -> str:
    return profile_text(db, "en", contacts=False)[:14000]


def _description(db: Session, session: InterviewSession) -> str:
    if session.application_id:
        application = db.get(Application, session.application_id, populate_existing=True)
        if application is not None:
            return application.job_description or ""
    return ""


# ---------------------------------------------------------------------------
# Questions and answers
# ---------------------------------------------------------------------------

def generate_questions(db: Session, session_id: int, data: GenerateQuestions) -> dict:
    session = get_session(db, session_id)
    kind, role, company = session.kind, session.role, session.company
    order = len(session.questions)
    description = _description(db, session)
    profile = _profile(db)
    db.rollback()  # Release the read snapshot before the provider call.
    items, source = agent.questions(
        kind, role, company, description, profile, data.count,
        data.provider, data.model, data.effort,
    )
    for index, item in enumerate(items):
        db.add(InterviewQuestion(
            session_id=session_id, kind=item["kind"], topic=item["topic"],
            question=item["question"], guidance=item["guidance"], source=source,
            display_order=order + index,
        ))
    db.commit()
    return serialize_session(get_session(db, session_id), questions=True)


def log_question(db: Session, session_id: int, data: LogQuestion) -> dict:
    session = get_session(db, session_id)
    question = InterviewQuestion(
        session_id=session.id, kind=data.kind, topic=data.topic, question=data.question,
        guidance=None, source="manual", display_order=len(session.questions),
    )
    db.add(question)
    db.flush()
    if data.answer:
        db.add(InterviewAnswer(question_id=question.id, answer=data.answer,
                               feedback=data.feedback, score=data.score))
    db.commit()
    db.refresh(question)
    return serialize_question(question)


def submit_answer(db: Session, session_id: int, data: AnswerQuestion) -> dict:
    session = get_session(db, session_id)
    question = db.get(InterviewQuestion, data.question_id, populate_existing=True)
    if question is None or question.session_id != session.id:
        raise HTTPException(409, "This question does not belong to the interview.")
    question_id = question.id
    kind, text = question.kind, question.question
    db.rollback()
    result, _source = agent.feedback(kind, text, data.answer,
                                     data.provider, data.model, data.effort)
    score = int(result["score"]) if result["score"] else None
    existing = db.query(InterviewAnswer).filter_by(question_id=question_id).first()
    if existing is None:
        answer = InterviewAnswer(question_id=question_id, answer=data.answer.strip(),
                                 feedback=result["feedback"] or None, score=score)
        db.add(answer)
    else:
        existing.answer = data.answer.strip()
        existing.feedback = result["feedback"] or None
        existing.score = score
        answer = existing
    db.commit()
    db.refresh(answer)
    return {"question_id": question_id, "answer": serialize_answer(answer)}


# ---------------------------------------------------------------------------
# Coaching tools (stateless)
# ---------------------------------------------------------------------------

def prepare_star(db: Session, data: PrepareStar) -> dict:
    db.rollback()
    result, source = agent.star(data.question, _profile(db), data.provider, data.model, data.effort)
    return {"question": data.question, **result, "source": source}


def salary_advice(db: Session, data: SalaryAdvice) -> dict:
    role, company = data.role, data.company
    if data.application_id:
        application = db.get(Application, data.application_id, populate_existing=True)
        if application is None:
            raise HTTPException(409, "Choose an available job.")
        role, company = application.job_title, application.company or ""
    db.rollback()
    result, source = agent.salary(role, company, data.offer, data.provider, data.model, data.effort)
    return {"role": role, "company": company, **result, "source": source}


def followup(db: Session, data: FollowUp) -> dict:
    role, company = data.role, data.company
    if data.application_id:
        application = db.get(Application, data.application_id, populate_existing=True)
        if application is None:
            raise HTTPException(409, "Choose an available job.")
        role, company = application.job_title, application.company or ""
    db.rollback()
    result, source = agent.followup(data.kind, role, company, data.provider, data.model, data.effort)
    return {"kind": data.kind, "role": role, "company": company, **result, "source": source}
