"""Deterministic, reviewable memory suggestions.

Suggestions are derived entirely from the user's own data — experiences,
projects, application outcomes and applied chat decisions — with a human
readable origin reference. Nothing is sent to a provider and nothing is added
to the knowledge base until the user accepts a suggestion.
"""
from __future__ import annotations

from collections import Counter

from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.assistant import Memory, Turn
from app.models.memory_index import MemorySuggestion
from app.models.profile_experience import ExperienceEntry
from app.models.profile_project import ProjectEntry
from app.services.application import normalize_search

MAX_TEXT = 2500
MAX_TOTAL = 30
MAX_BULLETS = 4


def _company_label(company: str | None) -> str:
    return company.strip() if company and company.strip() else "a company"


def _experience_candidates(db: Session) -> list[tuple[str, str, str, str, str]]:
    candidates: list[tuple[str, str, str, str, str]] = []
    entries = db.query(ExperienceEntry).order_by(
        ExperienceEntry.display_order, ExperienceEntry.id).all()
    for entry in entries:
        origin = f"Experience · {entry.company} — {entry.job_title}"
        bullets = [b.content.strip() for b in entry.bullets if b.content and b.content.strip()]
        for bullet in bullets[:MAX_BULLETS]:
            candidates.append((bullet, "professional", "resume", origin, "experience"))
        if entry.summary and entry.summary.strip():
            candidates.append((entry.summary.strip(), "professional", "resume", origin, "experience"))
    return candidates


def _project_candidates(db: Session) -> list[tuple[str, str, str, str, str]]:
    candidates: list[tuple[str, str, str, str, str]] = []
    entries = db.query(ProjectEntry).order_by(ProjectEntry.display_order, ProjectEntry.id).all()
    for entry in entries:
        origin = f"Project · {entry.name}"
        bullets = [b.content.strip() for b in entry.bullets if b.content and b.content.strip()]
        for bullet in bullets[:MAX_BULLETS]:
            candidates.append((bullet, "professional", "resume", origin, "project"))
        if entry.description and entry.description.strip():
            candidates.append((entry.description.strip(), "professional", "resume", origin, "project"))
    return candidates


def _application_candidates(db: Session) -> list[tuple[str, str, str, str, str]]:
    candidates: list[tuple[str, str, str, str, str]] = []
    apps = db.query(Application).order_by(
        Application.applied_at.desc(), Application.id.desc()).limit(200).all()
    outcomes = {"offered": "received an offer", "rejected": "was rejected", "closed": "was closed"}
    for app in apps:
        company = _company_label(app.company)
        origin = f"Application · {app.job_title} at {company}"
        if app.status in outcomes:
            text = f"Applied to {app.job_title} at {company} and {outcomes[app.status]}."
            candidates.append((text, "historical", "private", origin, "application"))
        if any(h.stage == "interview" for h in app.history):
            text = f"Interviewed for {app.job_title} at {company}."
            candidates.append((text, "historical", "private", origin, "application"))
    return candidates


def _chat_candidates(db: Session) -> list[tuple[str, str, str, str, str]]:
    candidates: list[tuple[str, str, str, str, str]] = []
    turns = db.query(Turn).filter(Turn.state == "applied", Turn.proposal.isnot(None)).order_by(
        Turn.id.desc()).limit(100).all()
    for turn in turns:
        proposal = turn.proposal or {}
        action = proposal.get("action")
        values = proposal.get("values") or {}
        if action == "link_resume":
            link = proposal.get("link") or {}
            job, resume = link.get("job") or "", link.get("resume") or ""
            if job and resume:
                candidates.append((f"You sent resume “{resume}” to {job}.", "historical", "private",
                                   "Chat · your decision", "chat"))
        elif action == "profile":
            field, value = values.get("field"), values.get("value")
            if field and value:
                candidates.append((f"Your {field} is set to “{value}”.", "preferences", "chat",
                                   "Chat · your answer", "chat"))
    return candidates


def _preference_candidates(db: Session) -> list[tuple[str, str, str, str, str]]:
    candidates: list[tuple[str, str, str, str, str]] = []
    apps = db.query(Application).filter(Application.archived_at.is_(None)).all()
    if len(apps) >= 2:
        modes = Counter(a.work_mode for a in apps if a.work_mode)
        if modes:
            mode, _count = modes.most_common(1)[0]
            candidates.append((f"You mostly apply to {mode} roles.", "preferences", "chat",
                               f"Derived from your {len(apps)} applications", "application"))
        platforms = Counter(a.platform.name for a in apps if a.platform)
        if platforms:
            platform, _count = platforms.most_common(1)[0]
            candidates.append((f"You apply most often via {platform}.", "preferences", "chat",
                               f"Derived from your {len(apps)} applications", "application"))
    return candidates


def pending(db: Session) -> list[MemorySuggestion]:
    return db.query(MemorySuggestion).filter_by(status="pending").order_by(
        MemorySuggestion.id).all()


def generate(db: Session) -> list[MemorySuggestion]:
    """Create new pending suggestions and return every pending suggestion.

    Already-known texts (existing notes or earlier suggestions) are skipped so
    the same item is never offered twice.
    """
    existing = {normalize_search(r.text) for r in db.query(Memory).all()}
    seen = existing | {normalize_search(s.text) for s in db.query(MemorySuggestion).all()}

    candidates: list[tuple[str, str, str, str, str]] = []
    candidates.extend(_experience_candidates(db))
    candidates.extend(_project_candidates(db))
    candidates.extend(_application_candidates(db))
    candidates.extend(_chat_candidates(db))
    candidates.extend(_preference_candidates(db))

    added = 0
    for text, kind, scope, origin, origin_type in candidates:
        text = text.strip()
        if not text:
            continue
        key = normalize_search(text)
        if key in seen:
            continue
        seen.add(key)
        db.add(MemorySuggestion(text=text[:MAX_TEXT], kind=kind, scope=scope,
                                origin=origin[:500], origin_type=origin_type, status="pending"))
        added += 1
        if added >= MAX_TOTAL:
            break
    db.flush()
    return pending(db)
