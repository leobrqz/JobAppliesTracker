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


class JobPlatformCreate(BaseModel):
    name: str
    icon: Optional[str] = None
    base_url: Optional[str] = None
    applications_url: Optional[str] = None
    registered_at: datetime
    manual_resume: bool = False

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _required_name(value)

    @field_validator("icon", "base_url", "applications_url", mode="before")
    @classmethod
    def normalize_optional(cls, value: object) -> object:
        return _blank_to_none(value)


class JobPlatformUpdate(BaseModel):
    name: Optional[str] = None
    icon: Optional[str] = None
    base_url: Optional[str] = None
    applications_url: Optional[str] = None
    registered_at: Optional[datetime] = None
    manual_resume: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _required_name(value)

    @field_validator("icon", "base_url", "applications_url", mode="before")
    @classmethod
    def normalize_optional(cls, value: object) -> object:
        return _blank_to_none(value)


class JobPlatformResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    name: str
    icon: Optional[str]
    base_url: Optional[str]
    applications_url: Optional[str]
    registered_at: datetime
    manual_resume: bool
    created_at: datetime
    updated_at: datetime
