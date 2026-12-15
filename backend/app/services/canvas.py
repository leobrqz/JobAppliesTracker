"""Local, append-only snapshots of editable Studio documents."""
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.models.resume import CanvasVersion
from app.services.resume_limits import MAX_TEXT


class Section(BaseModel):
    id: UUID
    title: str = Field(max_length=100)
    text: str = Field(max_length=MAX_TEXT)
    # Each line references an entry in the document's source dictionary.
    origins: list[int] = Field(max_length=MAX_TEXT)


class Document(BaseModel):
    document_id: UUID
    name: str = Field(min_length=1, max_length=160)
    sections: list[Section] = Field(min_length=1, max_length=500)
    sources: list[str] = Field(min_length=1, max_length=500)
    template: Literal["modern", "classic"]
    letter: str = Field(default="", max_length=MAX_TEXT)
    job_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def check_sections(self):
        text = "\n".join(section.text for section in self.sections)
        if not self.name.strip() or not text.strip() or len(text) > MAX_TEXT:
            raise ValueError("A name and a resume up to 40,000 characters are required.")
        if len({section.id for section in self.sections}) != len(self.sections):
            raise ValueError("Duplicate section ID.")
        if any(not source or len(source) > 500 for source in self.sources):
            raise ValueError("Invalid source.")
        for section in self.sections:
            if section.text.count("\n") + 1 != len(section.origins) or any(
                index < 0 or index >= len(self.sources) for index in section.origins
            ):
                raise ValueError("Each line needs a valid source.")
        return self


def summary(row):
    return {"id": row.id, "document_id": row.document_id, "name": row.name, "created_at": row.created_at}


def save(db: Session, snapshot: Document):
    row = CanvasVersion(document_id=str(snapshot.document_id), name=snapshot.name,
                        payload=snapshot.model_dump(mode="json"))
    db.add(row)
    db.commit()
    return summary(row)


def history(db: Session, document_id: UUID | None):
    query = db.query(CanvasVersion.id, CanvasVersion.document_id, CanvasVersion.name, CanvasVersion.created_at)
    if document_id:
        query = query.filter(CanvasVersion.document_id == str(document_id))
    return [summary(row) for row in query.order_by(CanvasVersion.id.desc())]


def read(db: Session, version_id: int):
    row = db.get(CanvasVersion, version_id)
    if not row:
        raise HTTPException(404, "Version not found.")
    return row.payload
