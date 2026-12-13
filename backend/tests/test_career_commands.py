"""Tests for the career assistant CLI commands and MCP tools."""

import asyncio
import json
import os
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from mcp import Client, StdioServerParameters
import pytest
from pydantic import ValidationError

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _stdio(db_path: Path) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"},
        cwd=str(BACKEND_DIR),
    )


def _insert_turn(db_path: Path, thread: str, *, question: str = "q", answer: str = "a",
                 state: str = "answered", proposal: dict | None = None) -> int:
    with sqlite3.connect(db_path) as connection:
        cursor = connection.execute(
            "INSERT INTO assistant_turn "
            "(thread, question, answer, provider, model, attachments, proposal, state, created_at) "
            "VALUES (?, ?, ?, ?, NULL, NULL, ?, ?, CURRENT_TIMESTAMP)",
            (thread, question, answer, "codex", json.dumps(proposal) if proposal else None, state),
        )
        return cursor.lastrowid


def _insert_saved_job(db_path: Path) -> int:
    with sqlite3.connect(db_path) as connection:
        cursor = connection.execute(
            "INSERT INTO application "
            "(platform_id, job_title, company, job_description, current_stage, status, applied_at) "
            "VALUES (1, 'Backend Engineer', 'Acme', 'Requirements: Python and SQL.', 'Saved', 'saved', ?) ",
            ("2026-03-01 00:00:00",),
        )
        return cursor.lastrowid


def _insert_interview(db_path: Path, application_id: int) -> None:
    with sqlite3.connect(db_path) as connection:
        cursor = connection.execute(
            "INSERT INTO interview_session (application_id, role, company, kind, mode, status) "
            "VALUES (?, 'Backend Engineer', 'Acme', 'technical', 'practice', 'open')",
            (application_id,),
        )
        connection.execute(
            "INSERT INTO interview_question (session_id, kind, topic, question, source, display_order) "
            "VALUES (?, 'technical', 'SQL', 'How would you optimize this query?', 'offline', 0)",
            (cursor.lastrowid,),
        )


def _mcp_payload(result):
    assert result.is_error is False, result.content
    return json.loads(result.content[0].text)


def _mcp_list(result):
    assert result.is_error is False, result.content
    return result.structured_content["result"]


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def test_cli_lists_conversation_threads_and_turns(cli, sqlite_db: Path):
    first = str(uuid4())
    second = str(uuid4())
    _insert_turn(sqlite_db, first, question="first question", answer="first answer")
    _insert_turn(sqlite_db, first, question="second question", answer="second answer")
    _insert_turn(sqlite_db, second, question="other question", answer="other answer")

    threads = json.loads(cli("threads", "--json").stdout)
    assert [row["id"] for row in threads] == [second, first]
    assert threads[0]["title"].startswith("other question")

    turns = json.loads(cli("turns", first, "--json").stdout)
    assert [row["question"] for row in turns] == ["first question", "second question"]
    assert [row["state"] for row in turns] == ["answered", "answered"]

    invalid = cli("turns", "not-a-uuid", "--json")
    assert invalid.returncode == 2
    assert "invalid thread id" in json.loads(invalid.stdout)["error"]


def test_cli_revise_requires_thread_and_draft(cli):
    missing_thread = cli("revise", "--draft", "1", "hello")
    assert missing_thread.returncode == 2
    assert "required" in missing_thread.stderr

    missing_draft = cli("revise", "--thread", str(uuid4()), "hello")
    assert missing_draft.returncode == 2
    assert "required" in missing_draft.stderr

    unknown = cli("revise", "--thread", str(uuid4()), "--draft", "1", "hello", "--json")
    assert unknown.returncode == 1
    assert json.loads(unknown.stdout)["error"] == "Conversation no longer exists."


def test_cli_analytics_use_current_services(cli, sqlite_db: Path):
    job_id = _insert_saved_job(sqlite_db)
    _insert_interview(sqlite_db, job_id)

    overview = cli("insights", "--json")
    assert overview.returncode == 0, overview.stderr
    summary = json.loads(overview.stdout)["summary"]
    assert summary["total_saved"] == 1 and summary["total_applications"] == 0

    match = cli("match", str(job_id), "--json")
    assert match.returncode == 0, match.stderr
    matched = json.loads(match.stdout)
    assert matched["job"]["job_title"] == "Backend Engineer"
    assert matched["resume"]["used_profile_fallback"] is True

    history = cli("interviews", "--job", str(job_id), "--json")
    assert history.returncode == 0, history.stderr
    assert json.loads(history.stdout)[0]["question"] == "How would you optimize this query?"

    human_overview = cli("insights")
    assert "Pipeline overview" in human_overview.stdout
    assert not human_overview.stdout.lstrip().startswith("{")
    human_match = cli("match", str(job_id))
    assert "Match: Backend Engineer" in human_match.stdout
    assert "Overall:" in human_match.stdout
    assert not human_match.stdout.lstrip().startswith("{")
    human_history = cli("interviews", "--job", str(job_id))
    assert "Interview history:" in human_history.stdout
    assert "How would you optimize this query?" not in human_history.stdout


def test_cli_decisions_require_the_reviewed_version(cli, sqlite_db: Path):
    turn_id = _insert_turn(
        sqlite_db, str(uuid4()), state="pending",
        proposal={"action": "remember", "values": {"text": "Automated 7 reports.",
                                                        "kind": "achievement", "scope": "chat"}},
    )
    missing = cli("apply", str(turn_id))
    assert missing.returncode == 2
    assert "required" in missing.stderr

    applied = cli("apply", str(turn_id), "--version", "1", "--json")
    assert applied.returncode == 0, applied.stderr
    assert json.loads(applied.stdout)["version"] == 2

    stale = cli("dismiss", str(turn_id), "--version", "1", "--json")
    assert stale.returncode == 1
    assert "changed" in json.loads(stale.stdout)["error"]


# --------------------------------------------------------------------------- #
# MCP
# --------------------------------------------------------------------------- #


def test_mcp_career_knowledge(sqlite_db: Path):
    with sqlite3.connect(sqlite_db) as connection:
        connection.execute(
            "INSERT INTO profile_memory (text, kind, scope, source, version, updated_at) "
            "VALUES ('private fact', 'background', 'private', 'manual', 1, CURRENT_TIMESTAMP)"
        )

    async def scenario():
        async with Client(_stdio(sqlite_db)) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert {
                "list_knowledge_notes", "create_knowledge_note", "update_knowledge_note",
                "delete_knowledge_note", "ask_assistant", "list_conversation_threads",
                "get_conversation_history", "decide_turn", "career_overview", "match_job",
                "rank_saved_jobs", "interview_history",
            } <= tools

            unconfirmed = await client.call_tool("create_knowledge_note", {"text": "x"})
            assert unconfirmed.is_error is True
            assert "confirm=true" in unconfirmed.content[0].text

            private = await client.call_tool(
                "create_knowledge_note", {"text": "x", "scope": "private", "confirm": True}
            )
            assert private.is_error is True
            assert "private" in private.content[0].text

            note = _mcp_payload(
                await client.call_tool(
                    "create_knowledge_note",
                    {"text": "Automated 42 reports.", "scope": "resume", "confirm": True},
                )
            )
            assert note["version"] == 1

            # The private note seeded above is hidden.
            listed = _mcp_list(await client.call_tool("list_knowledge_notes", {}))
            assert [row["text"] for row in listed] == ["Automated 42 reports."]

            updated = _mcp_payload(
                await client.call_tool(
                    "update_knowledge_note",
                    {"note_id": note["id"], "version": 1, "text": "Automated 99 reports.", "confirm": True},
                )
            )
            assert updated["version"] == 2

            stale = await client.call_tool(
                "update_knowledge_note",
                {"note_id": note["id"], "version": 1, "text": "stale", "confirm": True},
            )
            assert stale.is_error is True

            unconfirmed_delete = await client.call_tool(
                "delete_knowledge_note", {"note_id": note["id"], "version": 2}
            )
            assert unconfirmed_delete.is_error is True

            deleted = _mcp_payload(
                await client.call_tool(
                    "delete_knowledge_note", {"note_id": note["id"], "version": 2, "confirm": True}
                )
            )
            assert deleted["deleted"] is True
            assert _mcp_list(await client.call_tool("list_knowledge_notes", {})) == []

    asyncio.run(scenario())


def test_mcp_career_conversations_and_decisions(sqlite_db: Path):
    thread = str(uuid4())
    apply_id = _insert_turn(
        sqlite_db, thread, question="Remember this", answer="OK", state="pending",
        proposal={"action": "remember", "values": {"text": "Automated 7 reports.",
                                                    "kind": "achievement", "scope": "chat"}},
    )
    dismiss_id = _insert_turn(
        sqlite_db, thread, question="Dismiss this", answer="OK", state="pending",
        proposal={"action": "remember", "values": {"text": "never mind",
                                                    "kind": "achievement", "scope": "chat"}},
    )

    async def scenario():
        async with Client(_stdio(sqlite_db)) as client:
            threads = _mcp_list(await client.call_tool("list_conversation_threads", {}))
            assert [row["id"] for row in threads] == [thread]

            history = _mcp_list(await client.call_tool("get_conversation_history", {"thread": thread}))
            assert [row["id"] for row in history] == [apply_id, dismiss_id]

            unconfirmed = await client.call_tool(
                "decide_turn", {"turn_id": apply_id, "decision": "apply", "version": 1}
            )
            assert unconfirmed.is_error is True and "confirm=true" in unconfirmed.content[0].text

            applied = _mcp_payload(
                await client.call_tool("decide_turn", {"turn_id": apply_id, "decision": "apply", "confirm": True, "version": 1})
            )
            assert applied["state"] == "applied" and applied["version"] == 2

            stale = await client.call_tool(
                "decide_turn", {"turn_id": apply_id, "decision": "dismiss", "confirm": True, "version": 1}
            )
            assert stale.is_error is True and "changed" in stale.content[0].text

            dismissed = _mcp_payload(
                await client.call_tool("decide_turn", {"turn_id": dismiss_id, "decision": "dismiss", "confirm": True, "version": 1})
            )
            assert dismissed["state"] == "dismissed"

            # Only the approved note was written.
            notes = _mcp_list(await client.call_tool("list_knowledge_notes", {}))
            assert [row["text"] for row in notes] == ["Automated 7 reports."]

    asyncio.run(scenario())


def test_mcp_career_assistant_and_analytics_use_current_services(sqlite_db: Path):
    job_id = _insert_saved_job(sqlite_db)
    _insert_interview(sqlite_db, job_id)

    async def scenario():
        async with Client(_stdio(sqlite_db)) as client:
            bad_provider = await client.call_tool("ask_assistant", {"question": "hi", "provider": "bogus"})
            assert bad_provider.is_error is True

            overview = _mcp_payload(await client.call_tool("career_overview", {}))
            assert overview["summary"]["total_saved"] == 1

            match = _mcp_payload(await client.call_tool("match_job", {"job_id": job_id}))
            assert match["job"]["job_title"] == "Backend Engineer"
            assert match["resume"]["used_profile_fallback"] is True

            ranked = _mcp_payload(await client.call_tool(
                "rank_saved_jobs", {"cv_scope": "profile", "limit": 5}))
            assert ranked["count"] == 1 and ranked["jobs"][0]["id"] == job_id
            assert ranked["resume"]["used_profile_fallback"] is True
            assert "job_description" not in ranked["jobs"][0]

            missing_resume = await client.call_tool(
                "rank_saved_jobs", {"cv_scope": "resume"})
            assert missing_resume.is_error is True and "resume_id" in missing_resume.content[0].text
            ambiguous_scope = await client.call_tool(
                "rank_saved_jobs", {"cv_scope": "profile", "resume_id": 1})
            assert ambiguous_scope.is_error is True

            interviews = _mcp_list(await client.call_tool("interview_history", {"job_id": job_id}))
            assert interviews[0]["question"] == "How would you optimize this query?"

    asyncio.run(scenario())


# --------------------------------------------------------------------------- #
# Agent and MCP contracts
# --------------------------------------------------------------------------- #


def test_agent_compare_jobs_tool_is_typed_bounded_and_cv_scoped(monkeypatch):
    from types import SimpleNamespace

    from app.ai.tools.workspace import CONTRACTS, Workspace
    from app.services import insights

    schema, _ = CONTRACTS["compare_jobs"]
    assert schema.model_fields["cv_scope"].is_required()
    assert schema.model_validate({"cv_scope": "profile"}).limit == 5
    with pytest.raises(ValidationError):
        schema.model_validate({"cv_scope": "profile", "limit": 6})

    db = object()
    calls = []
    result = {"resume": {"id": None, "used_profile_fallback": True}, "count": 1,
              "jobs": [{"id": 1, "job_title": "Backend Engineer"}]}
    monkeypatch.setattr(insights, "compare_jobs", lambda session, resume_id, limit: (
        calls.append((session, resume_id, limit)) or result))

    workspace = Workspace.__new__(Workspace)
    workspace.db = db
    workspace.data = SimpleNamespace(resume_ids=[7])
    workspace.extra = {"sources": []}
    workspace.emit = lambda *_args: None
    assert workspace.execute("compare_jobs", {"cv_scope": "profile", "limit": 5}) == result
    assert calls == [(db, None, 5)]

    resume_result = {**result, "resume": {"id": 7, "used_profile_fallback": False}}
    monkeypatch.setattr(insights, "compare_jobs", lambda session, resume_id, limit: resume_result)
    assert workspace.execute("compare_jobs", {"cv_scope": "resume", "resume_id": 7}) == resume_result
    with pytest.raises(ValueError, match="Attach the resume"):
        workspace.execute("compare_jobs", {"cv_scope": "resume", "resume_id": 8})
    with pytest.raises(ValueError, match="Omit resume_id"):
        workspace.execute("compare_jobs", {"cv_scope": "profile", "resume_id": 7})


def test_mcp_career_tools_use_the_injected_session_factory(monkeypatch):
    from app import mcp_career
    from app.services import insights

    class Registry:
        def __init__(self):
            self.tools = {}

        def tool(self):
            def register(function):
                self.tools[function.__name__] = function
                return function
            return register

    marker = object()
    entered = []

    @contextmanager
    def session_factory():
        entered.append(True)
        yield marker

    monkeypatch.setattr(insights, "overview", lambda db: {"used_session": db is marker})
    monkeypatch.setattr(insights, "compare_jobs", lambda db, resume_id, limit: {
        "used_session": db is marker, "resume_id": resume_id, "limit": limit,
    })
    registry = Registry()
    mcp_career.register(registry, session_factory, lambda function: function)

    assert registry.tools["career_overview"]() == {"used_session": True}
    assert registry.tools["rank_saved_jobs"](cv_scope="profile", limit=5) == {
        "used_session": True, "resume_id": None, "limit": 5,
    }
    assert len(entered) == 2
