from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.contact import ContactCreate, ContactResponse, ContactUpdate
from app.services import contact as contact_service

router = APIRouter(prefix="/api/contacts", tags=["contacts"])


@router.get("/", response_model=list[ContactResponse])
def list_contacts(
    application_id: Optional[int] = None,
    q: Optional[str] = None,
    limit: Optional[int] = None,
    db: Session = Depends(get_db),
) -> list[ContactResponse]:
    return contact_service.get_contacts(
        db, application_id=application_id, q=q, limit=limit
    )


@router.post("/", response_model=ContactResponse, status_code=201)
def create_contact(data: ContactCreate, db: Session = Depends(get_db)) -> ContactResponse:
    return contact_service.create_contact(db, data)


@router.get("/{contact_id}", response_model=ContactResponse)
def get_contact(contact_id: int, db: Session = Depends(get_db)) -> ContactResponse:
    contact = contact_service.get_contact(db, contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    return contact


@router.patch("/{contact_id}", response_model=ContactResponse)
def update_contact(
    contact_id: int, data: ContactUpdate, db: Session = Depends(get_db)
) -> ContactResponse:
    contact = contact_service.update_contact(db, contact_id, data)
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    return contact


@router.delete("/{contact_id}", status_code=204)
def delete_contact(contact_id: int, db: Session = Depends(get_db)) -> Response:
    if not contact_service.delete_contact(db, contact_id):
        raise HTTPException(status_code=404, detail="Contact not found")
    return Response(status_code=204)
