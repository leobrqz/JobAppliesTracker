from datetime import datetime
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.appointment import Appointment
from app.schemas.appointment import AppointmentCreate, AppointmentUpdate


def _ensure_span(starts_at: Optional[datetime], ends_at: Optional[datetime]) -> None:
    if starts_at is not None and ends_at is not None and ends_at < starts_at:
        raise HTTPException(status_code=400, detail="ends_at must be later than starts_at")


def get_appointment(db: Session, appointment_id: int) -> Appointment | None:
    return db.query(Appointment).filter(Appointment.id == appointment_id).first()


def get_appointments(
    db: Session,
    application_id: Optional[int] = None,
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
) -> list[Appointment]:
    query = db.query(Appointment)
    if application_id is not None:
        query = query.filter(Appointment.application_id == application_id)
    if start is not None:
        query = query.filter(Appointment.starts_at >= start)
    if end is not None:
        query = query.filter(Appointment.starts_at <= end)
    return query.order_by(Appointment.starts_at.asc()).all()


def create_appointment(db: Session, data: AppointmentCreate) -> Appointment:
    _ensure_span(data.starts_at, data.ends_at)
    appointment = Appointment(
        application_id=data.application_id,
        title=data.title,
        type=data.type,
        platform=data.platform,
        meeting_url=data.meeting_url,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        notes=data.notes,
    )
    db.add(appointment)
    db.commit()
    db.refresh(appointment)
    return appointment


def update_appointment(db: Session, appointment_id: int, data: AppointmentUpdate) -> Appointment | None:
    appointment = get_appointment(db, appointment_id)
    if appointment is None:
        return None
    updates = data.model_dump(exclude_unset=True)
    _ensure_span(
        updates.get("starts_at", appointment.starts_at),
        updates.get("ends_at", appointment.ends_at),
    )
    for field, value in updates.items():
        setattr(appointment, field, value)
    db.commit()
    db.refresh(appointment)
    return appointment


def delete_appointment(db: Session, appointment_id: int) -> bool:
    appointment = get_appointment(db, appointment_id)
    if appointment is None:
        return False
    db.delete(appointment)
    db.commit()
    return True
