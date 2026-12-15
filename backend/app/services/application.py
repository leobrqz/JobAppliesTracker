import unicodedata
from datetime import date, datetime, time
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session, defer

from app.models.application import Application
from app.schemas.application import ApplicationCreate, ApplicationUpdate
from app.core import utcnow
from app.core.constants import normalize_status
from app.services.application_history import _append_history_and_update_stage
from app.services.stage import validate_stage
from app.services.resume_analysis import _MN_TABLE


def normalize_search(value: str) -> str:
    """Lowercase and strip accents so "hibrido" matches "Híbrido"."""
    decomposed = unicodedata.normalize("NFD", value)
    without_accents = decomposed.translate(_MN_TABLE)
    return " ".join(without_accents.lower().split())


def _normalize_salary_fields(application: Application) -> None:
    if application.salary is None:
        application.salary_currency = None
        application.pay_period = None


def get_application(db: Session, application_id: int) -> Application | None:
    return db.query(Application).filter(Application.id == application_id).first()


def get_applications(
    db: Session,
    status: Optional[str] = None,
    stage: Optional[str] = None,
    platform_id: Optional[int] = None,
    company_id: Optional[int] = None,
    archived: bool = False,
    work_mode: Optional[str] = None,
    q: Optional[str] = None,
    limit: Optional[int] = None,
    defer_description: bool = False,
) -> list[Application]:
    query = db.query(Application)
    if defer_description:
        query = query.options(defer(Application.job_description))
    if archived:
        query = query.filter(Application.archived_at.is_not(None))
    else:
        query = query.filter(Application.archived_at.is_(None))
    if status is not None:
        try:
            status = normalize_status(status)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        query = query.filter(Application.status == status)
    if stage is not None:
        stage = validate_stage(db, stage)
        query = query.filter(Application.current_stage == stage)
    if platform_id is not None:
        query = query.filter(Application.platform_id == platform_id)
    if company_id is not None:
        query = query.filter(Application.company_id == company_id)
    if work_mode is not None:
        query = query.filter(Application.work_mode == work_mode)
    if q and q.strip():
        from sqlalchemy.orm import joinedload

        query = query.options(joinedload(Application.platform))
    results = query.order_by(Application.applied_at.desc(), Application.id.desc()).all()

    if q and q.strip():
        needle = normalize_search(q)
        results = [
            application
            for application in results
            if needle
            in normalize_search(
                " ".join(
                    filter(
                        None,
                        [
                            application.job_title,
                            application.company or "",
                            application.current_stage,
                            application.status,
                            application.contract_type or "",
                            application.seniority or "",
                            application.platform.name if application.platform else "",
                        ],
                    )
                )
            )
        ]

    if limit is not None:
        results = results[: max(limit, 0)]
    return results


def create_application(db: Session, data: ApplicationCreate) -> Application:
    applied_at_dt = datetime.combine(data.applied_at, time.min)
    stage = validate_stage(db, data.current_stage)

    application = Application(
        platform_id=data.platform_id,
        job_title=data.job_title,
        company=data.company,
        company_id=data.company_id,
        salary=data.salary,
        salary_currency=data.salary_currency,
        pay_period=data.pay_period,
        seniority=data.seniority,
        contract_type=data.contract_type,
        work_mode=data.work_mode,
        application_url=data.application_url,
        job_description=data.job_description,
        current_stage=stage,
        status=data.status,
        applied_at=applied_at_dt,
        resume_id=data.resume_id,
    )
    _normalize_salary_fields(application)
    db.add(application)
    db.flush()

    _append_history_and_update_stage(
        db=db,
        application=application,
        stage=stage,
        date=applied_at_dt,
        notes=None,
    )
    db.commit()
    db.refresh(application)
    return application


def update_application(db: Session, application_id: int, data: ApplicationUpdate) -> Application | None:
    application = get_application(db, application_id)
    if application is None:
        return None
    previous_status = application.status
    updates = data.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field == "applied_at" and isinstance(value, date) and not isinstance(value, datetime):
            value = datetime.combine(value, time.min)
        setattr(application, field, value)
    _normalize_salary_fields(application)

    # "Save Job" keeps a pre-application bookmark with its own date. When it is
    # marked as applied, move the first history entry to the real application
    # date, otherwise response/stage metrics count the saved time as waiting.
    if previous_status == "saved" and application.status != "saved":
        if "applied_at" not in updates:
            application.applied_at = datetime.now()
        entries = sorted(application.history, key=lambda entry: (entry.date, entry.id))
        if entries:
            entries[0].date = application.applied_at

    db.commit()
    db.refresh(application)
    return application


def delete_application(db: Session, application_id: int) -> bool:
    from app.services.application_document import (
        collect_application_document_paths,
        delete_document_files,
    )

    application = get_application(db, application_id)
    if application is None:
        return False
    stored_paths = collect_application_document_paths(db, application_id)
    db.delete(application)
    db.commit()
    delete_document_files(stored_paths)
    return True


def archive_application(db: Session, application_id: int) -> Application | None:
    application = get_application(db, application_id)
    if application is None:
        return None
    application.archived_at = utcnow()
    db.commit()
    db.refresh(application)
    return application


def restore_application(db: Session, application_id: int) -> Application | None:
    application = get_application(db, application_id)
    if application is None:
        return None
    application.archived_at = None
    db.commit()
    db.refresh(application)
    return application


def serialize_application(application: Application) -> dict:
    """Plain dictionary shared by the CLI and the MCP server."""
    return {
        "id": application.id,
        "job_title": application.job_title,
        "company": application.company,
        "work_mode": application.work_mode,
        "contract_type": application.contract_type,
        "seniority": application.seniority,
        "status": application.status,
        "stage": application.current_stage,
        "applied_at": application.applied_at.date().isoformat() if application.applied_at else None,
        "application_url": application.application_url,
        "job_description": application.job_description,
        "platform": application.platform.name if application.platform else None,
        "platform_id": application.platform_id,
        "salary": str(application.salary) if application.salary is not None else None,
        "salary_currency": application.salary_currency,
        "pay_period": application.pay_period,
        "company_id": application.company_id,
        "resume_id": application.resume_id,
        "archived_at": application.archived_at.isoformat() if application.archived_at else None,
        "created_at": application.created_at.isoformat() if application.created_at else None,
        "updated_at": application.updated_at.isoformat() if application.updated_at else None,
    }
