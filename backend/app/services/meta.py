"""Stages, statuses and counts used by the UI, the CLI and the MCP server."""

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.constants import PAY_PERIODS, STAGES, STATUSES, WORK_MODES
from app.models.application import Application


def get_stage_counts(db: Session, *, archived: bool = False) -> list[dict]:
    query = db.query(Application.current_stage, func.count(Application.id))
    if archived:
        query = query.filter(Application.archived_at.is_not(None))
    else:
        query = query.filter(Application.archived_at.is_(None))
    counts = dict(query.group_by(Application.current_stage).all())

    ordered = list(STAGES)
    for name in sorted(counts):
        if name not in ordered:
            ordered.append(name)
    return [{"name": name, "count": int(counts.get(name, 0))} for name in ordered]


def get_meta(db: Session) -> dict:
    return {
        "work_modes": list(WORK_MODES),
        "statuses": list(STATUSES),
        "stages": get_stage_counts(db),
        "pay_periods": list(PAY_PERIODS),
    }


def get_stats(db: Session) -> dict:
    active = db.query(func.count(Application.id)).filter(Application.archived_at.is_(None)).scalar() or 0
    archived = db.query(func.count(Application.id)).filter(Application.archived_at.is_not(None)).scalar() or 0
    by_status = dict(
        db.query(Application.status, func.count(Application.id))
        .filter(Application.archived_at.is_(None))
        .group_by(Application.status)
        .all()
    )
    by_work_mode = dict(
        db.query(Application.work_mode, func.count(Application.id))
        .filter(Application.archived_at.is_(None))
        .group_by(Application.work_mode)
        .all()
    )
    return {
        "active": int(active),
        "archived": int(archived),
        "total": int(active) + int(archived),
        "by_status": {key: int(value) for key, value in by_status.items() if key is not None},
        "by_work_mode": {key: int(value) for key, value in by_work_mode.items() if key is not None},
        "by_stage": get_stage_counts(db),
        "offers": int(by_status.get("offered", 0)),
    }
