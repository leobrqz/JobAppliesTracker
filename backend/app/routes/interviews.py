from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services import interviews
from app.services.interviews import (
    AnswerQuestion,
    CreateSession,
    FollowUp,
    GenerateQuestions,
    LogQuestion,
    PrepareStar,
    SalaryAdvice,
)

router = APIRouter(prefix="/api/interviews", tags=["interviews"])


@router.get("/")
def root(compact: bool = Query(default=False), db: Session = Depends(get_db)):
    return interviews.workspace(db, include_descriptions=not compact)


@router.get("/history")
def history_route(job_id: int | None = Query(default=None, gt=0), db: Session = Depends(get_db)):
    return interviews.history(db, job_id)


@router.get("/{session_id}")
def session_detail(session_id: int, db: Session = Depends(get_db)):
    return interviews.serialize_session(interviews.get_session(db, session_id), questions=True)


@router.post("/")
def create(data: CreateSession, db: Session = Depends(get_db)):
    return interviews.serialize_session(interviews.create_session(db, data))


@router.delete("/{session_id}")
def delete(session_id: int, db: Session = Depends(get_db)):
    interviews.delete_session(db, session_id)
    return {"deleted": session_id}


@router.post("/{session_id}/questions")
def generate(session_id: int, data: GenerateQuestions, db: Session = Depends(get_db)):
    return interviews.generate_questions(db, session_id, data)


@router.post("/{session_id}/log")
def log(session_id: int, data: LogQuestion, db: Session = Depends(get_db)):
    return interviews.log_question(db, session_id, data)


@router.post("/{session_id}/answer")
def answer(session_id: int, data: AnswerQuestion, db: Session = Depends(get_db)):
    return interviews.submit_answer(db, session_id, data)


@router.post("/prepare")
def prepare(data: PrepareStar, db: Session = Depends(get_db)):
    return interviews.prepare_star(db, data)


@router.post("/salary")
def salary(data: SalaryAdvice, db: Session = Depends(get_db)):
    return interviews.salary_advice(db, data)


@router.post("/followup")
def followup(data: FollowUp, db: Session = Depends(get_db)):
    return interviews.followup(db, data)
