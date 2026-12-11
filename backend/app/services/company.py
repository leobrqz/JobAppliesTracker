from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.company import Company
from app.schemas.company import CompanyCreate, CompanyUpdate


def get_company(db: Session, company_id: int) -> Company | None:
    return db.query(Company).filter(Company.id == company_id).first()


def get_companies(db: Session, search: Optional[str] = None) -> list[Company]:
    query = db.query(Company)
    if search:
        query = query.filter(Company.name.ilike(f"%{search}%"))
    return query.order_by(Company.name).all()


def resolve_company(db: Session, name: str | None) -> Company | None:
    """Find or create a company by name, like the web form does.

    Used by the CLI and the MCP server so applications created outside the UI
    are linked to the company directory too.
    """
    clean = (name or "").strip()
    if not clean:
        return None
    company = (
        db.query(Company)
        .filter(func.lower(Company.name) == clean.lower())
        .order_by(Company.id)
        .first()
    )
    if company is not None:
        return company

    # Flush only: the caller commits once with the application. Data written
    # here is rolled back if the application is rejected afterwards.
    company = Company(name=clean)
    db.add(company)
    db.flush()
    db.query(Application).filter(
        func.lower(Application.company) == func.lower(clean),
        Application.company_id.is_(None),
        Application.company.isnot(None),
    ).update({"company_id": company.id}, synchronize_session=False)
    return company


def create_company(db: Session, data: CompanyCreate) -> Company:
    company = Company(
        name=data.name,
        website=data.website,
        notes=data.notes,
    )
    db.add(company)
    try:
        db.flush()

        # Auto-link existing applications that share the same company name (free-text, not yet linked)
        db.query(Application).filter(
            func.lower(Application.company) == func.lower(data.name),
            Application.company_id.is_(None),
            Application.company.isnot(None),
        ).update({"company_id": company.id}, synchronize_session=False)

        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A company with this name already exists")

    db.refresh(company)
    return company


def update_company(db: Session, company_id: int, data: CompanyUpdate) -> Company | None:
    company = get_company(db, company_id)
    if company is None:
        return None

    if data.name is not None and data.name.strip() != company.name:
        new_name = data.name.strip()
        # Keep linked applications' company text in sync with the new name
        db.query(Application).filter(
            Application.company_id == company_id,
        ).update({"company": new_name}, synchronize_session=False)

    for field, value in data.model_dump(exclude_unset=True).items():
        if field == "name" and value is not None:
            value = value.strip()
        setattr(company, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A company with this name already exists")
    db.refresh(company)
    return company


def delete_company(db: Session, company_id: int) -> bool:
    company = get_company(db, company_id)
    if company is None:
        return False
    db.delete(company)
    db.commit()
    return True
