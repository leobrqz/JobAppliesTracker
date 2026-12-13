"""MCP tools for the career assistant: knowledge, conversations and analytics.

Imported by ``app.mcp_server`` so the stdio server exposes the assistant next to
the application tools. Writes (note CRUD and proposal decisions) require
``confirm=true``, and private notes are never returned. Analytics use the same
``app.services.insights`` / ``app.services.interviews`` services as the API.
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import Field

from app.cli_career import (
    note_public_dict,
    threads_payload,
    turn_dict,
    turns_payload,
)


def register(mcp, session_factory, expected_errors) -> None:
    # ------------------------------------------------------------------ #
    # Knowledge
    # ------------------------------------------------------------------ #

    @mcp.tool()
    @expected_errors
    def list_knowledge_notes(
        query: Annotated[Optional[str], Field(description="Filter by note text")] = None,
    ) -> list[dict]:
        """List profile knowledge notes. Private notes are never returned."""
        from app.services import knowledge

        with session_factory() as db:
            rows = [row for row in knowledge.all_notes(db, query or "") if row.scope != "private"]
            return [note_public_dict(row) for row in rows]

    @mcp.tool()
    @expected_errors
    def create_knowledge_note(
        text: Annotated[str, Field(description="Note text", min_length=1, max_length=2500)],
        kind: Annotated[
            str, Field(description="achievement, project, background, preference or writing")
        ] = "achievement",
        scope: Annotated[str, Field(description="resume or chat; private is not allowed here")] = "chat",
        confirm: Annotated[bool, Field(description="Must be true to write")] = False,
    ) -> dict:
        """Create a profile knowledge note. Requires confirm=true. Private scope is rejected."""
        from app.services import knowledge

        if not confirm:
            raise ValueError("pass confirm=true to create a note")
        if scope == "private":
            raise ValueError("private notes cannot be created or read through MCP")
        note = knowledge.Note(text=text, kind=kind, scope=scope)
        with session_factory() as db:
            row = knowledge.write(db, note, "mcp")
            db.commit()
            return note_public_dict(row)

    @mcp.tool()
    @expected_errors
    def update_knowledge_note(
        note_id: Annotated[int, Field(description="Note id", ge=1)],
        version: Annotated[int, Field(description="Current version", ge=1)],
        text: Annotated[Optional[str], Field(description="New text")] = None,
        kind: Annotated[Optional[str], Field(description="New kind")] = None,
        scope: Annotated[Optional[str], Field(description="New scope (resume or chat)")] = None,
        confirm: Annotated[bool, Field(description="Must be true to write")] = False,
    ) -> dict:
        """Edit a note. Requires confirm=true and the current version."""
        from app.services import knowledge

        if not confirm:
            raise ValueError("pass confirm=true to update a note")
        with session_factory() as db:
            current = knowledge.check_version(db, knowledge.Revision(id=note_id, version=version))
            if current.scope == "private":
                raise ValueError("private notes cannot be read or modified through MCP")
            merged = {"text": current.text, "kind": current.kind, "scope": current.scope}
            if text is not None:
                merged["text"] = text
            if kind is not None:
                merged["kind"] = kind
            if scope is not None:
                merged["scope"] = scope
            if merged["scope"] == "private":
                raise ValueError("private notes cannot be created or read through MCP")
            note = knowledge.Note(**merged)
            row = knowledge.write(db, note, "mcp", knowledge.Revision(id=note_id, version=version))
            db.commit()
            return note_public_dict(row)

    @mcp.tool()
    @expected_errors
    def delete_knowledge_note(
        note_id: Annotated[int, Field(description="Note id", ge=1)],
        version: Annotated[int, Field(description="Current version", ge=1)],
        confirm: Annotated[bool, Field(description="Must be true to delete")] = False,
    ) -> dict:
        """Delete a note. Requires confirm=true and the current version."""
        from app.services import knowledge

        if not confirm:
            raise ValueError("pass confirm=true to delete a note")
        with session_factory() as db:
            current = knowledge.check_version(db, knowledge.Revision(id=note_id, version=version))
            if current.scope == "private":
                raise ValueError("private notes cannot be read or modified through MCP")
            knowledge.remove(db, knowledge.Revision(id=note_id, version=version))
            db.commit()
            return {"id": note_id, "deleted": True}

    # ------------------------------------------------------------------ #
    # Assistant
    # ------------------------------------------------------------------ #

    @mcp.tool()
    @expected_errors
    def ask_assistant(
        question: Annotated[str, Field(description="Your question", min_length=1, max_length=12000)],
        provider: Annotated[str, Field(description="codex, openai or anthropic")] = "codex",
        model: Annotated[Optional[str], Field(description="Override the provider's model")] = None,
        effort: Annotated[Optional[str], Field(description="Reasoning effort")] = None,
        thread: Annotated[Optional[str], Field(description="Continue a conversation thread (UUID)")] = None,
        resume_ids: Annotated[Optional[list[int]], Field(description="Resume ids to share, up to two")] = None,
        draft_id: Annotated[Optional[int], Field(description="Draft turn id to revise (pass thread too)")] = None,
    ) -> dict:
        """Ask the assistant. Returns a proposal you must approve or dismiss with decide_turn.

        To revise an existing draft, pass both thread and draft_id. Additional
        proposals from the same turn are returned in ``turns``.
        """
        from app.ai.streaming.chat import process
        from app.services import assistant

        data = assistant.Question(
            question=question,
            thread=UUID(thread) if thread else None,
            resume_ids=resume_ids or [],
            draft_id=draft_id,
            provider=provider,
            model=model,
            effort=effort,
        )
        with session_factory() as db:
            result = asyncio.run(process(db, data, lambda *args: None))
        turns = [turn_dict(row) for row in (result.get("turns") or [])]
        if not turns:
            raise ValueError("The assistant did not return a result.")
        payload = turns[0]
        if len(turns) > 1:
            payload["turns"] = turns
        return payload

    @mcp.tool()
    @expected_errors
    def list_conversation_threads(
        query: Annotated[Optional[str], Field(description="Search titles, questions and answers")] = None,
    ) -> list[dict]:
        """List assistant conversation threads, newest first, including branch parents."""
        with session_factory() as db:
            return threads_payload(db, query or "")

    @mcp.tool()
    @expected_errors
    def get_conversation_history(
        thread: Annotated[str, Field(description="Conversation thread id (UUID)")],
    ) -> list[dict]:
        """List the turns of one conversation, oldest first, with their versions."""
        with session_factory() as db:
            return turns_payload(db, UUID(thread))

    @mcp.tool()
    @expected_errors
    def decide_turn(
        turn_id: Annotated[int, Field(description="Turn id", ge=1)],
        decision: Annotated[str, Field(description="apply or dismiss")],
        version: Annotated[int, Field(description="Current version you reviewed", ge=1)],
        confirm: Annotated[bool, Field(description="Must be true to apply or dismiss")] = False,
    ) -> dict:
        """Approve (apply) or dismiss a pending proposal. Requires confirm=true.

        Pass the version returned by ask_assistant/get_conversation_history. An
        edited draft bumps its version, so a stale approval is rejected.
        """
        from app.services import assistant

        if not confirm:
            raise ValueError("pass confirm=true to apply or dismiss a proposal")
        if decision not in ("apply", "dismiss"):
            raise ValueError("decision must be 'apply' or 'dismiss'")
        with session_factory() as db:
            return turn_dict(assistant.decide(db, turn_id, decision == "apply", version))

    # ------------------------------------------------------------------ #
    # Analytics
    # ------------------------------------------------------------------ #

    @mcp.tool()
    @expected_errors
    def career_overview() -> dict:
        """Job and resume analytics overview."""
        from app.services import insights

        with session_factory() as db:
            return insights.overview(db)

    @mcp.tool()
    @expected_errors
    def rank_saved_jobs(
        cv_scope: Annotated[
            Literal["profile", "resume"],
            Field(description="Choose profile fallback or an explicitly selected saved resume"),
        ],
        resume_id: Annotated[Optional[int], Field(description="Required for cv_scope='resume'", ge=1)] = None,
        limit: Annotated[int, Field(description="Maximum number of ranked jobs (up to five)", ge=1, le=5)] = 5,
    ) -> dict:
        """Rank up to five saved jobs using a short score summary and explicit CV scope."""
        from app.services import insights

        if cv_scope == "resume" and resume_id is None:
            raise ValueError("pass resume_id when cv_scope is 'resume'")
        if cv_scope == "profile" and resume_id is not None:
            raise ValueError("omit resume_id when cv_scope is 'profile'")
        with session_factory() as db:
            return insights.compare_jobs(db, resume_id=resume_id, limit=limit)

    @mcp.tool()
    @expected_errors
    def match_job(
        job_id: Annotated[int, Field(description="Application id", ge=1)],
        resume_id: Annotated[Optional[int], Field(description="Resume id (default: profile fallback)", ge=1)] = None,
    ) -> dict:
        """Match a job against a resume (or the profile fallback)."""
        from app.services import insights

        with session_factory() as db:
            return insights.match_job(db, job_id, resume_id)

    @mcp.tool()
    @expected_errors
    def interview_history(
        job_id: Annotated[Optional[int], Field(description="Only this application", ge=1)] = None,
    ) -> list[dict]:
        """Interview history and analytics."""
        from app.services import interviews

        with session_factory() as db:
            return interviews.history(db, job_id)
