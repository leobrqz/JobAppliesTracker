"""Configurable pipeline stages shared by the API, CLI and MCP server.

Stages are stored by name on applications and history rows. Renaming a stage
rewrites those references in the same transaction, so history is preserved.
A stage that is still referenced cannot be deleted.
"""

from typing import Iterable

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.constants import STAGES, normalize_stage
from app.models.application import Application
from app.models.application_history import ApplicationHistory
from app.models.stage import Stage


def ensure_default_stages(db: Session) -> None:
    """Seed the default pipeline when the table is empty.

    Migrated databases already contain the defaults. This lazy seed also keeps
    test databases created straight from the SQLAlchemy metadata usable.
    """
    if db.query(func.count(Stage.id)).scalar():
        return
    for position, name in enumerate(STAGES):
        db.add(Stage(name=name, position=position))
    db.flush()


def list_stages(db: Session) -> list[Stage]:
    ensure_default_stages(db)
    return db.query(Stage).order_by(Stage.position.asc(), Stage.id.asc()).all()


def stage_names(db: Session) -> list[str]:
    return [stage.name for stage in list_stages(db)]


def validate_stage(db: Session, value: str, *, field: str = "stage") -> str:
    """Normalize and validate a stage against the configured pipeline."""
    try:
        name = normalize_stage(value)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    names = stage_names(db)
    if not name:
        raise HTTPException(status_code=400, detail=f"{field} is required")
    if name not in names:
        accepted = ", ".join(names)
        raise HTTPException(status_code=400, detail=f"{field} must be one of: {accepted}")
    return name


def get_stage_counts(db: Session, *, archived: bool = False) -> list[dict]:
    query = db.query(Application.current_stage, func.count(Application.id))
    if archived:
        query = query.filter(Application.archived_at.is_not(None))
    else:
        query = query.filter(Application.archived_at.is_(None))
    counts = dict(query.group_by(Application.current_stage).all())

    ordered = [stage.name for stage in list_stages(db)]
    for name in sorted(counts):
        if name not in ordered:
            ordered.append(name)
    return [{"name": name, "count": int(counts.get(name, 0))} for name in ordered]


def create_stage(db: Session, name: str) -> Stage:
    ensure_default_stages(db)
    try:
        cleaned = normalize_stage(name)
    except ValueError as error:
        raise HTTPException(status_code=400, detail="stage name cannot be blank") from error
    exists = db.query(Stage).filter(Stage.name == cleaned).first()
    if exists is not None:
        raise HTTPException(status_code=409, detail=f"stage '{cleaned}' already exists")
    highest = db.query(func.max(Stage.position)).scalar()
    stage = Stage(name=cleaned, position=(highest or 0) + 1)
    db.add(stage)
    db.commit()
    db.refresh(stage)
    return stage


def _rename_references(db: Session, old: str, new: str) -> None:
    db.query(Application).filter(Application.current_stage == old).update(
        {Application.current_stage: new}, synchronize_session=False
    )
    db.query(ApplicationHistory).filter(ApplicationHistory.stage == old).update(
        {ApplicationHistory.stage: new}, synchronize_session=False
    )


def update_stage(db: Session, stage_id: int, *, name: str | None = None, position: int | None = None) -> Stage:
    stage = db.query(Stage).filter(Stage.id == stage_id).first()
    if stage is None:
        raise HTTPException(status_code=404, detail="Stage not found")

    if name is not None:
        try:
            cleaned = normalize_stage(name)
        except ValueError as error:
            raise HTTPException(status_code=400, detail="stage name cannot be blank") from error
        if cleaned != stage.name:
            duplicate = db.query(Stage).filter(Stage.name == cleaned, Stage.id != stage_id).first()
            if duplicate is not None:
                raise HTTPException(status_code=409, detail=f"stage '{cleaned}' already exists")
            _rename_references(db, stage.name, cleaned)
            stage.name = cleaned

    if position is not None:
        stage.position = position

    db.commit()
    db.refresh(stage)
    return stage


def reorder_stages(db: Session, ids: Iterable[int]) -> list[Stage]:
    stages = list_stages(db)
    by_id = {stage.id: stage for stage in stages}
    ordered_ids = list(ids)
    if len(ordered_ids) != len(set(ordered_ids)) or set(ordered_ids) != set(by_id):
        raise HTTPException(
            status_code=400,
            detail="reorder must include every stage exactly once",
        )
    for position, stage_id in enumerate(ordered_ids):
        by_id[stage_id].position = position
    db.commit()
    return list_stages(db)


def delete_stage(db: Session, stage_id: int) -> bool:
    stage = db.query(Stage).filter(Stage.id == stage_id).first()
    if stage is None:
        return False

    total = db.query(func.count(Stage.id)).scalar() or 0
    if total <= 1:
        raise HTTPException(status_code=400, detail="At least one pipeline stage must remain")

    in_use = (
        db.query(func.count(Application.id)).filter(Application.current_stage == stage.name).scalar() or 0
    ) + (
        db.query(func.count(ApplicationHistory.id))
        .filter(ApplicationHistory.stage == stage.name)
        .scalar()
        or 0
    )
    if in_use:
        raise HTTPException(
            status_code=409,
            detail=(
                f"stage '{stage.name}' is used by {in_use} application or history entry(s). "
                "Rename it instead to keep the history."
            ),
        )

    db.delete(stage)
    db.commit()
    return True
