from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.constants import (
    DEFAULT_ACTION_PRIORITY,
    DEFAULT_ACTION_STATUS,
    normalize_action_priority,
    normalize_action_status,
)


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        return value.strip() or None
    return value


def _required_title(value: str) -> str:
    title = value.strip()
    if not title:
        raise ValueError("title is required")
    if len(title) > 255:
        raise ValueError("title must be at most 255 characters")
    return title


def _validate_deadline(due_at: Optional[datetime], remind_at: Optional[datetime]) -> None:
    if due_at is not None and remind_at is not None and remind_at > due_at:
        raise ValueError("remind_at must not be later than the deadline (due_at)")


class ChecklistItemCreate(BaseModel):
    label: str
    done: bool = False
    position: Optional[int] = Field(default=None, ge=0)

    @field_validator("label")
    @classmethod
    def validate_label(cls, value: str) -> str:
        label = value.strip()
        if not label:
            raise ValueError("label is required")
        if len(label) > 255:
            raise ValueError("label must be at most 255 characters")
        return label


class ChecklistItemUpdate(BaseModel):
    label: Optional[str] = None
    done: Optional[bool] = None
    position: Optional[int] = Field(default=None, ge=0)

    @field_validator("label")
    @classmethod
    def validate_label(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        label = value.strip()
        if not label:
            raise ValueError("label is required")
        if len(label) > 255:
            raise ValueError("label must be at most 255 characters")
        return label


class ActionCreate(BaseModel):
    application_id: int = Field(ge=1)
    title: str
    description: Optional[str] = None
    status: str = DEFAULT_ACTION_STATUS
    priority: str = DEFAULT_ACTION_PRIORITY
    due_at: Optional[datetime] = None
    remind_at: Optional[datetime] = None
    contact_id: Optional[int] = Field(default=None, ge=1)
    # Convenience for the web form, the CLI and MCP: create the checklist along
    # with the action instead of issuing one request per item.
    checklist: Optional[list[str]] = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _required_title(value)

    @field_validator("status", mode="before")
    @classmethod
    def validate_status(cls, value: str) -> str:
        return normalize_action_status(value)

    @field_validator("priority", mode="before")
    @classmethod
    def validate_priority(cls, value: str) -> str:
        return normalize_action_priority(value)

    @field_validator("description", mode="before")
    @classmethod
    def normalize_description(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("checklist")
    @classmethod
    def normalize_checklist(cls, value: Optional[list[str]]) -> Optional[list[str]]:
        if value is None:
            return None
        labels: list[str] = []
        for item in value:
            label = str(item).strip()
            if not label:
                raise ValueError("checklist items cannot be blank")
            if len(label) > 255:
                raise ValueError("checklist items must be at most 255 characters")
            labels.append(label)
        return labels

    @model_validator(mode="after")
    def deadline_rules(self) -> "ActionCreate":
        _validate_deadline(self.due_at, self.remind_at)
        return self


class ActionUpdate(BaseModel):
    application_id: Optional[int] = Field(default=None, ge=1)
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None
    due_at: Optional[datetime] = None
    remind_at: Optional[datetime] = None
    contact_id: Optional[int] = Field(default=None, ge=1)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _required_title(value)

    @field_validator("status", mode="before")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> str:
        return normalize_action_status(value)  # type: ignore[arg-type]

    @field_validator("priority", mode="before")
    @classmethod
    def validate_priority(cls, value: Optional[str]) -> str:
        return normalize_action_priority(value)  # type: ignore[arg-type]

    @field_validator("description", mode="before")
    @classmethod
    def normalize_description(cls, value: object) -> object:
        return _blank_to_none(value)

    @model_validator(mode="after")
    def deadline_rules(self) -> "ActionUpdate":
        _validate_deadline(self.due_at, self.remind_at)
        return self


class ChecklistItemResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    action_id: int
    label: str
    done: bool
    position: int
    created_at: datetime
    updated_at: datetime


class ActionResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    application_id: int
    contact_id: Optional[int]
    title: str
    description: Optional[str]
    status: str
    priority: str
    due_at: Optional[datetime]
    remind_at: Optional[datetime]
    completed_at: Optional[datetime]
    checklist: list[ChecklistItemResponse]
    created_at: datetime
    updated_at: datetime
