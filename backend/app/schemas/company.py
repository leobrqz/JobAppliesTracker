from datetime import datetime
from typing import Optional

from pydantic import BaseModel, field_validator


def _required_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise ValueError("name is required")
    return name


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        return value.strip() or None
    return value


class CompanyCreate(BaseModel):
    name: str
    website: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _required_name(value)

    @field_validator("website", "notes", mode="before")
    @classmethod
    def normalize_optional(cls, value: object) -> object:
        return _blank_to_none(value)


class CompanyUpdate(BaseModel):
    name: Optional[str] = None
    website: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _required_name(value)

    @field_validator("website", "notes", mode="before")
    @classmethod
    def normalize_optional(cls, value: object) -> object:
        return _blank_to_none(value)


class CompanyResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    name: str
    website: Optional[str]
    notes: Optional[str]
    created_at: datetime
    updated_at: datetime
