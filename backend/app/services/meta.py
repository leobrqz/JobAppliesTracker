"""Stages, statuses and counts used by the UI, the CLI and the MCP server."""

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.constants import PAY_PERIODS, STATUSES, WORK_MODES
from app.models.application import Application
from app.services.stage import get_stage_counts, stage_names


def get_meta(db: Session) -> dict:
    return {
        "work_modes": list(WORK_MODES),
        "statuses": list(STATUSES),
        "stages": get_stage_counts(db),
        "stage_options": stage_names(db),
        "pay_periods": list(PAY_PERIODS),
    }


def get_stats(db: Session) -> dict:
    active = db.query(func.count(Application.id)).filter(Application.archived_at.is_(None)).scalar() or 0
    archived = db.query(func.count(Application.id)).filter(Application.archived_at.is_not(None)).scalar() or 0
    saved = (
        db.query(func.count(Application.id))
        .filter(Application.archived_at.is_(None), Application.status == "saved")
        .scalar()
        or 0
    )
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
        "saved": int(saved),
        "total": int(active) + int(archived),
        "by_status": {key: int(value) for key, value in by_status.items() if key is not None},
        "by_work_mode": {key: int(value) for key, value in by_work_mode.items() if key is not None},
        "by_stage": get_stage_counts(db),
        "offers": int(by_status.get("offered", 0)),
    }
