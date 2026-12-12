from datetime import datetime
from typing import Optional

from pydantic import BaseModel, field_validator, model_validator


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        return value.strip() or None
    return value


def _validate_span(starts_at: Optional[datetime], ends_at: Optional[datetime]) -> None:
    if starts_at is not None and ends_at is not None and ends_at < starts_at:
        raise ValueError("ends_at must be later than starts_at")


class AppointmentCreate(BaseModel):
    application_id: Optional[int] = None
    title: str
    type: str
    platform: Optional[str] = None
    meeting_url: Optional[str] = None
    starts_at: datetime
    ends_at: Optional[datetime] = None
    notes: Optional[str] = None

    @field_validator("platform", "meeting_url", "notes", mode="before")
    @classmethod
    def normalize_optional(cls, value: object) -> object:
        return _blank_to_none(value)

    @model_validator(mode="after")
    def end_after_start(self) -> "AppointmentCreate":
        _validate_span(self.starts_at, self.ends_at)
        return self


class AppointmentUpdate(BaseModel):
    application_id: Optional[int] = None
    title: Optional[str] = None
    type: Optional[str] = None
    platform: Optional[str] = None
    meeting_url: Optional[str] = None
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    notes: Optional[str] = None

    @field_validator("platform", "meeting_url", "notes", mode="before")
    @classmethod
    def normalize_optional(cls, value: object) -> object:
        return _blank_to_none(value)

    @model_validator(mode="after")
    def end_after_start(self) -> "AppointmentUpdate":
        if self.starts_at is not None and self.ends_at is not None:
            _validate_span(self.starts_at, self.ends_at)
        return self


class AppointmentResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    application_id: Optional[int]
    title: str
    type: str
    platform: Optional[str]
    meeting_url: Optional[str]
    starts_at: datetime
    ends_at: Optional[datetime]
    notes: Optional[str]
    created_at: datetime
    updated_at: datetime
