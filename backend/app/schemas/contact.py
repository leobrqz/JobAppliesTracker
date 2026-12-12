import re
from datetime import datetime
from typing import Optional
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        return value.strip() or None
    return value


def _required_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise ValueError("name is required")
    if len(name) > 200:
        raise ValueError("name must be at most 200 characters")
    return name


def _validate_email(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    email = value.strip()
    if not email:
        return None
    if len(email) > 254 or EMAIL_RE.fullmatch(email) is None:
        raise ValueError("email must be a valid address")
    return email


def _validate_url(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    url = value.strip()
    if not url:
        return None
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("linkedin_url must be an absolute http:// or https:// URL")
    return url


def _short_text(value: Optional[str], field: str, limit: int) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > limit:
        raise ValueError(f"{field} must be at most {limit} characters")
    return cleaned


class ContactCreate(BaseModel):
    application_id: int = Field(ge=1)
    name: str
    role: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _required_name(value)

    @field_validator("role", mode="before")
    @classmethod
    def normalize_role(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: Optional[str]) -> Optional[str]:
        return _validate_email(value)

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("linkedin_url")
    @classmethod
    def validate_url(cls, value: Optional[str]) -> Optional[str]:
        return _validate_url(value)

    @field_validator("notes", mode="before")
    @classmethod
    def normalize_notes(cls, value: object) -> object:
        return _blank_to_none(value)

    def model_post_init(self, _context) -> None:
        self.role = _short_text(self.role, "role", 120)
        self.phone = _short_text(self.phone, "phone", 50)


class ContactUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _required_name(value)

    @field_validator("role", mode="before")
    @classmethod
    def normalize_role(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: Optional[str]) -> Optional[str]:
        return _validate_email(value)

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("linkedin_url")
    @classmethod
    def validate_url(cls, value: Optional[str]) -> Optional[str]:
        return _validate_url(value)

    @field_validator("notes", mode="before")
    @classmethod
    def normalize_notes(cls, value: object) -> object:
        return _blank_to_none(value)

    def model_post_init(self, _context) -> None:
        self.role = _short_text(self.role, "role", 120)
        self.phone = _short_text(self.phone, "phone", 50)


class ContactResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    application_id: int
    name: str
    role: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    linkedin_url: Optional[str]
    notes: Optional[str]
    created_at: datetime
    updated_at: datetime
