from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import DEFAULT_ACTION_PRIORITY, DEFAULT_ACTION_STATUS
from app.core.database import Base


class Action(Base):
    """A task tied to a job application: a deadline, a reminder and a checklist."""

    __tablename__ = "action"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("application.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("contact.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=DEFAULT_ACTION_STATUS)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default=DEFAULT_ACTION_PRIORITY)
    due_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    remind_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now(), onupdate=func.now())

    application: Mapped["Application"] = relationship("Application", back_populates="actions")
    contact: Mapped[Optional["Contact"]] = relationship("Contact", back_populates="actions")
    checklist: Mapped[list["ActionChecklistItem"]] = relationship(
        "ActionChecklistItem",
        back_populates="action",
        cascade="all, delete-orphan",
        order_by="ActionChecklistItem.position, ActionChecklistItem.id",
    )


class ActionChecklistItem(Base):
    """One step inside an action's checklist."""

    __tablename__ = "action_checklist_item"

    id: Mapped[int] = mapped_column(primary_key=True)
    action_id: Mapped[int] = mapped_column(
        ForeignKey("action.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    done: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now(), onupdate=func.now())

    action: Mapped["Action"] = relationship("Action", back_populates="checklist")
