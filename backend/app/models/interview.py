from datetime import datetime
from typing import Optional

from sqlalchemy import ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class InterviewSession(Base):
    """A mock practice run or a log of a real interview for one job."""

    __tablename__ = "interview_session"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    # The job this interview belongs to. Kept nullable so deleting a job
    # (SET NULL) never erases interview history; role/company are snapshots.
    application_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("application.id", ondelete="SET NULL"), nullable=True, index=True
    )
    role: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    company: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # technical | behavioral | mixed
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="practice")  # practice | actual
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")  # open | done
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now(), onupdate=func.now())

    questions: Mapped[list["InterviewQuestion"]] = relationship(
        "InterviewQuestion",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="InterviewQuestion.display_order, InterviewQuestion.id",
    )


class InterviewQuestion(Base):
    """A single question, either generated for practice or logged from a real interview."""

    __tablename__ = "interview_question"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("interview_session.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # technical | behavioral
    topic: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    question: Mapped[str] = mapped_column(Text, nullable=False)
    guidance: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="offline")  # offline | provider id
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())

    session: Mapped["InterviewSession"] = relationship("InterviewSession", back_populates="questions")
    answer: Mapped[Optional["InterviewAnswer"]] = relationship(
        "InterviewAnswer",
        back_populates="question",
        cascade="all, delete-orphan",
        uselist=False,
    )


class InterviewAnswer(Base):
    """The candidate's answer plus the feedback it received."""

    __tablename__ = "interview_answer"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("interview_question.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    feedback: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 1..5
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now(), onupdate=func.now())

    question: Mapped["InterviewQuestion"] = relationship("InterviewQuestion", back_populates="answer")
