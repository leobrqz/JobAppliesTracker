"""CLI commands for the career assistant: conversations, draft revision and analytics.

Imported by ``app.cli`` next to ``cli_assistant``. Knowledge CRUD, ``ask`` and
``apply``/``dismiss`` already live in ``cli_assistant``, so this module adds
conversation history, draft revision through the same Pydantic AI pipeline as
the web app, and job/resume analytics. Everything heavy is imported lazily so
``jat --db`` still selects the right workspace before the database is opened.
"""

from __future__ import annotations

import asyncio
import json
import sys
from uuid import UUID

from app.cli_support import EXIT_OK, EXIT_USAGE, fail, print_table, write_json


# --------------------------------------------------------------------------- #
# Shared helpers (also used by app.mcp_career)
# --------------------------------------------------------------------------- #


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def note_public_dict(row) -> dict:
    """Serialize a memory row. Callers filter out ``scope == "private"`` first."""
    return {
        "id": row.id,
        "text": row.text,
        "kind": row.kind,
        "scope": row.scope,
        "version": row.version,
        "updated_at": _iso(row.updated_at),
    }


def turn_dict(turn) -> dict:
    """Serialize one assistant turn, from an ORM row or an encoded mapping."""

    def value(key, default=None):
        if isinstance(turn, dict):
            return turn.get(key, default)
        return getattr(turn, key, default)

    return {
        "id": value("id"),
        "thread": value("thread"),
        "question": value("question"),
        "answer": value("answer"),
        "provider": value("provider"),
        "model": value("model"),
        "attachments": value("attachments"),
        "proposal": value("proposal"),
        "state": value("state"),
        "version": int(value("version", 1) or 1),
        "created_at": _iso(value("created_at")),
    }


def threads_payload(db, query: str = "") -> list[dict]:
    """List conversations newest first, including pinned state and branch parent."""
    from sqlalchemy import func, or_

    from app.models.assistant import Conversation, Turn

    summaries = (
        db.query(
            Turn.thread,
            func.min(Turn.id).label("first_id"),
            func.max(Turn.id).label("last_id"),
        )
        .group_by(Turn.thread)
        .subquery()
    )
    title = func.coalesce(Conversation.title, func.substr(Turn.question, 1, 90))
    rows = (
        db.query(Turn.thread, title, Conversation.pinned, Conversation.parent)
        .join(summaries, Turn.id == summaries.c.first_id)
        .outerjoin(Conversation, Conversation.id == Turn.thread)
    )
    needle = query.strip()
    if needle:
        matches = (
            db.query(Turn.thread)
            .filter(
                or_(
                    Turn.question.icontains(needle, autoescape=True),
                    Turn.answer.icontains(needle, autoescape=True),
                )
            )
            .correlate(None)
        )
        rows = rows.filter(
            or_(title.icontains(needle, autoescape=True), Turn.thread.in_(matches))
        )
    rows = rows.order_by(
        func.coalesce(Conversation.pinned, False).desc(),
        summaries.c.last_id.desc(),
    )
    return [
        {
            "id": thread,
            "title": label or "",
            "pinned": bool(pinned),
            "parent": parent,
        }
        for thread, label, pinned, parent in rows
    ]


def turns_payload(db, thread: UUID) -> list[dict]:
    from app.models.assistant import Turn

    rows = db.query(Turn).filter_by(thread=str(thread)).order_by(Turn.id).all()
    return [turn_dict(turn) for turn in rows]


def _emit(payload: object, args) -> None:
    """Print concise human summaries; JSON retains the complete API payload."""
    if args.json:
        write_json(payload)
        return
    if isinstance(payload, dict) and isinstance(payload.get("summary"), dict):
        summary = payload["summary"]
        print("Pipeline overview")
        print(f"Applications: {summary.get('total_applications', 0)}; sample: {summary.get('sample_size', 0)}")
        print(f"Responses: {summary.get('responses', 0)} ({_percent(summary.get('response_rate'))})")
        print(f"Interviews: {summary.get('interviews', 0)} ({_percent(summary.get('interview_rate'))})")
        print(f"Offers: {summary.get('offers', 0)} ({_percent(summary.get('offer_rate'))})")
        print(f"Saved roles: {summary.get('total_saved', 0)}")
        return
    if isinstance(payload, dict) and isinstance(payload.get("dimensions"), list):
        job = payload.get("job") or {}
        resume = payload.get("resume") or {}
        title = " · ".join(part for part in (job.get("job_title"), job.get("company")) if part)
        print(f"Match: {title or 'Job'}")
        print(f"Overall: {_percent(payload.get('overall_score'))} ({payload.get('verdict', 'not enough data')})")
        print(f"CV: {resume.get('name') or 'profile data'}")
        for dimension in payload["dimensions"]:
            print(f"{dimension.get('label', dimension.get('key', 'Dimension'))}: {_percent(dimension.get('score'))}")
        return
    if isinstance(payload, list):
        scores = [item["score"] for item in payload if isinstance(item, dict) and item.get("score") is not None]
        average = sum(scores) / len(scores) if scores else None
        print(f"Interview history: {len(payload)} questions; {len(scores)} scored; average: {_score(average)}")
        return
    print("No summary available.")


def _percent(value) -> str:
    return "n/a" if value is None else f"{value:g}%"


def _score(value) -> str:
    return "n/a" if value is None else f"{value:g}/5"


def _print_turns_result(result, args) -> None:
    turns = [turn_dict(row) for row in (result.get("turns") or [])]
    if args.json:
        write_json({"thread": result.get("thread"), "turns": turns})
        return
    if not turns:
        print("(no turns)")
        return
    first = turns[0]
    print(f"{first['answer']}\nThread {first['thread']}")
    for turn in turns:
        if turn["proposal"]:
            print(
                f"#{turn['id']} {turn['state']} v{turn['version']}\n"
                + json.dumps(turn["proposal"], ensure_ascii=False, indent=2)
            )


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #


def cmd_threads(args) -> int:
    from app.core.database import SessionLocal

    with SessionLocal() as db:
        payload = threads_payload(db, args.q)
    if args.json:
        write_json(payload)
        return EXIT_OK
    print_table(
        ["pinned", "thread", "branch of", "title"],
        [
            [
                "yes" if row["pinned"] else "",
                row["id"],
                row["parent"] or "",
                row["title"],
            ]
            for row in payload
        ],
    )
    print(f"\n{len(payload)} conversation(s)")
    return EXIT_OK


def cmd_turns(args) -> int:
    from app.core.database import SessionLocal

    try:
        thread = UUID(args.thread)
    except ValueError:
        return fail(f"invalid thread id '{args.thread}'", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        payload = turns_payload(db, thread)
    if args.json:
        write_json(payload)
        return EXIT_OK
    if not payload:
        print("(no turns)")
        return EXIT_OK
    for turn in payload:
        print(
            f"#{turn['id']} [{turn['state']}] v{turn['version']} "
            f"{turn['question'][:72]}"
        )
        if turn["answer"]:
            print(f"  answer: {turn['answer'][:160]}")
        if turn["proposal"]:
            print(f"  proposal: {turn['proposal'].get('action')}")
    return EXIT_OK


def cmd_revise(args) -> int:
    from app.ai.streaming.chat import process
    from app.core.database import SessionLocal
    from app.services import assistant

    try:
        thread = UUID(args.thread)
    except ValueError:
        return fail(f"invalid thread id '{args.thread}'", as_json=args.json, code=EXIT_USAGE)
    question = sys.stdin.read() if args.question == "-" else args.question
    with SessionLocal() as db:
        data = assistant.Question(
            question=question,
            thread=thread,
            draft_id=args.draft,
            provider=args.provider,
            model=args.model,
            effort=args.effort,
        )
        result = asyncio.run(process(db, data, lambda *args: None))
    _print_turns_result(result, args)
    return EXIT_OK


def cmd_insights(args) -> int:
    from app.core.database import SessionLocal
    from app.services import insights

    with SessionLocal() as db:
        _emit(insights.overview(db), args)
    return EXIT_OK


def cmd_match(args) -> int:
    from app.core.database import SessionLocal
    from app.services import insights

    with SessionLocal() as db:
        _emit(insights.match_job(db, args.job_id, args.resume), args)
    return EXIT_OK


def cmd_interviews(args) -> int:
    from app.core.database import SessionLocal
    from app.services import interviews

    with SessionLocal() as db:
        _emit(interviews.history(db, args.job), args)
    return EXIT_OK


# --------------------------------------------------------------------------- #
# Registration
# --------------------------------------------------------------------------- #


def register(sub, with_common) -> None:
    threads = with_common(sub.add_parser("threads", help="list assistant conversation threads"))
    threads.add_argument("--q", default="", help="search titles, questions and answers")
    threads.set_defaults(func=cmd_threads)

    turns = with_common(sub.add_parser("turns", help="show the turns of one conversation"))
    turns.add_argument("thread", help="conversation thread id (UUID)")
    turns.set_defaults(func=cmd_turns)

    revise = with_common(sub.add_parser("revise", help="revise a resume draft in an existing conversation"))
    revise.add_argument("question", help="revision instruction, use - for stdin")
    revise.add_argument("--thread", required=True, help="conversation thread id (UUID)")
    revise.add_argument("--draft", required=True, type=int, help="turn id of the draft to revise")
    revise.add_argument("--provider", choices=("codex", "openai", "anthropic"), default="codex")
    revise.add_argument("--model")
    revise.add_argument("--effort")
    revise.set_defaults(func=cmd_revise)

    insights = with_common(sub.add_parser("insights", help="career analytics overview"))
    insights.set_defaults(func=cmd_insights)

    match = with_common(sub.add_parser("match", help="match a job against a resume or profile fallback"))
    match.add_argument("job_id", type=int)
    match.add_argument("--resume", type=int, help="resume id (default: profile fallback)")
    match.set_defaults(func=cmd_match)

    interviews = with_common(sub.add_parser("interviews", help="interview history and analytics"))
    interviews.add_argument("--job", type=int, help="only this application")
    interviews.set_defaults(func=cmd_interviews)
