from typing import Optional

from pydantic import BaseModel, field_validator


class StageCreate(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("stage name cannot be blank")
        if len(cleaned) > 100:
            raise ValueError("stage name must be at most 100 characters")
        return cleaned


class StageUpdate(BaseModel):
    name: Optional[str] = None
    position: Optional[int] = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("stage name cannot be blank")
        if len(cleaned) > 100:
            raise ValueError("stage name must be at most 100 characters")
        return cleaned

    @field_validator("position")
    @classmethod
    def positive_position(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and value < 0:
            raise ValueError("position cannot be negative")
        return value


class StageReorder(BaseModel):
    ids: list[int]


class StageResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    name: str
    position: int
    count: int = 0
