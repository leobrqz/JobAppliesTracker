from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, field_validator

DocumentType = Literal["resume", "cover_letter", "portfolio", "other"]


class ApplicationDocumentUpdate(BaseModel):
    name: Optional[str] = None
    document_type: Optional[DocumentType] = None
    description: Optional[str] = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("document name cannot be empty")
        return cleaned


class ApplicationDocumentResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    application_id: int
    name: str
    document_type: str
    file_name: Optional[str]
    content_type: Optional[str]
    size_bytes: int
    description: Optional[str]
    created_at: datetime
    updated_at: datetime
