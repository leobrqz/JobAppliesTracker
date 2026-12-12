from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.contact import Contact
from app.schemas.contact import ContactCreate, ContactUpdate
from app.services.application import get_application, normalize_search


def get_contact(db: Session, contact_id: int) -> Contact | None:
    return db.query(Contact).filter(Contact.id == contact_id).first()


def get_contacts(
    db: Session,
    *,
    application_id: Optional[int] = None,
    q: Optional[str] = None,
    limit: Optional[int] = None,
) -> list[Contact]:
    query = db.query(Contact)
    if application_id is not None:
        query = query.filter(Contact.application_id == application_id)
    results = query.order_by(Contact.name.asc(), Contact.id.asc()).all()

    if q and q.strip():
        needle = normalize_search(q)
        results = [
            contact
            for contact in results
            if needle
            in normalize_search(
                " ".join(
                    filter(
                        None,
                        [
                            contact.name,
                            contact.role or "",
                            contact.email or "",
                            contact.phone or "",
                            contact.notes or "",
                        ],
                    )
                )
            )
        ]

    if limit is not None:
        results = results[: max(limit, 0)]
    return results


def create_contact(db: Session, data: ContactCreate) -> Contact:
    if get_application(db, data.application_id) is None:
        raise HTTPException(
            status_code=404, detail=f"application {data.application_id} not found"
        )
    contact = Contact(**data.model_dump())
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return contact


def update_contact(db: Session, contact_id: int, data: ContactUpdate) -> Contact | None:
    contact = get_contact(db, contact_id)
    if contact is None:
        return None
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(contact, field, value)
    db.commit()
    db.refresh(contact)
    return contact


def delete_contact(db: Session, contact_id: int) -> bool:
    contact = get_contact(db, contact_id)
    if contact is None:
        return False
    db.delete(contact)
    db.commit()
    return True
