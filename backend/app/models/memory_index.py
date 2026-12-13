"""Locally cached embedding vectors and memory feature state.

These tables extend the curated knowledge base with semantic search without
ever sending note text to an external service unless the user opts a specific
note in. ``MemoryIndex`` is created only for explicitly indexed notes and is
invalidated on edit or delete. ``MemorySuggestion`` and ``MemoryPreference``
store reviewable suggestions and feature toggles. All three are introduced by
a single Alembic migration; see INTEGRATION.txt.
"""
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class MemoryIndex(Base):
    """One cached embedding vector per explicitly indexed memory note.

    ``text`` and ``version`` mirror the note at embedding time so a stale
    vector can be detected when the note is edited. The vector itself is a
    JSON-encoded list of floats; SQLite has no native vector column.
    """

    __tablename__ = "memory_index"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    memory_id: Mapped[int] = mapped_column(
        ForeignKey("profile_memory.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(nullable=False, default=1)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    vector: Mapped[str] = mapped_column(Text, nullable=False)  # JSON list[float]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MemorySuggestion(Base):
    """A deterministic, reviewable memory suggestion with an origin reference.

    ``status`` is pending, accepted or dismissed. ``memory_id`` links back to
    the note created when the user accepts the suggestion.
    """

    __tablename__ = "memory_suggestion"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="chat")
    origin: Mapped[str] = mapped_column(Text, nullable=False)
    origin_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    memory_id: Mapped[int | None] = mapped_column(
        ForeignKey("profile_memory.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MemoryPreference(Base):
    """Key/value preferences for the memory feature (e.g. semantic search)."""

    __tablename__ = "memory_preference"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
