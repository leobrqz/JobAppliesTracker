import unicodedata
from datetime import date, datetime, time
from typing import Optional

from sqlalchemy.orm import Session

from app.models.application import Application
from app.schemas.application import ApplicationCreate, ApplicationUpdate
from app.core import utcnow
from app.services.application_history import _append_history_and_update_stage


def normalize_search(value: str) -> str:
    """Lowercase and strip accents so "hibrido" matches "Híbrido"."""
    decomposed = unicodedata.normalize("NFD", value)
    without_accents = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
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
) -> list[Application]:
    query = db.query(Application)
    if archived:
        query = query.filter(Application.archived_at.is_not(None))
    else:
        query = query.filter(Application.archived_at.is_(None))
    if status is not None:
        query = query.filter(Application.status == status)
    if stage is not None:
        query = query.filter(Application.current_stage == stage)
    if platform_id is not None:
        query = query.filter(Application.platform_id == platform_id)
    if company_id is not None:
        query = query.filter(Application.company_id == company_id)
    if work_mode is not None:
        query = query.filter(Application.work_mode == work_mode)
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
        current_stage=data.current_stage,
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
        stage=data.current_stage,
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
    for field, value in data.model_dump(exclude_unset=True).items():
        if field == "applied_at" and isinstance(value, date) and not isinstance(value, datetime):
            value = datetime.combine(value, time.min)
        setattr(application, field, value)
    _normalize_salary_fields(application)
    db.commit()
    db.refresh(application)
    return application


def delete_application(db: Session, application_id: int) -> bool:
    application = get_application(db, application_id)
    if application is None:
        return False
    db.delete(application)
    db.commit()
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
