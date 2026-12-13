"""Explicit, bounded chat context. Mention lookups never expose contact or salary fields."""
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, PositiveInt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.profile_experience import ExperienceEntry
from app.models.profile_project import ProjectEntry
from app.models.resume import Resume
from app.services.application import normalize_search


class Reference(BaseModel):
    kind: Literal["experience", "project", "job"]
    id: PositiveInt


class Attachment(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=255)
    text: str = Field(min_length=1, max_length=40000)


def mentions(db: Session, query: str):
    needle = normalize_search(query.strip())
    matches = []
    for kind, cls, fields in (
        ("job", Application, [Application.job_title, Application.company]),
        ("resume", Resume, [Resume.name]),
        ("experience", ExperienceEntry, [ExperienceEntry.job_title, ExperienceEntry.company]),
        ("project", ProjectEntry, [ProjectEntry.name, ProjectEntry.role]),
    ):
        stmt = select(cls.id, *fields).order_by(cls.id.desc())
        if kind in ("job", "resume"):
            stmt = stmt.where(cls.archived_at.is_(None))
        count = 0
        for key, *values in db.execute(stmt):
            title = " · ".join(value for value in values if value)
            if needle and needle not in normalize_search(title) and needle != f"#{key}":
                continue
            matches.append(dict(id=key, kind=kind, title=title))
            count += 1
            if count == 6:
                break
    return matches


def resolve_context(db, references, files):
    result = []
    classes = {"job": Application, "experience": ExperienceEntry, "project": ProjectEntry}
    for kind, key in dict.fromkeys((ref.kind, ref.id) for ref in references):
        item = db.get(classes[kind], key)
        if not item or getattr(item, "archived_at", None):
            raise HTTPException(409, "A reference is unavailable. Remove it and try again.")
        if kind == "job":
            title = " · ".join(filter(None, (item.job_title, item.company)))
            text = item.job_description or ""
        else:
            title = item.name if kind == "project" else f"{item.job_title} · {item.company}"
            summary = item.description if kind == "project" else item.summary
            text = "\n".join([summary or "", *(bullet.content for bullet in item.bullets)])
        result.append(dict(kind=kind, id=key, title=title, text=text[:12000]))
    for index, file in enumerate(files, 1):
        result.append(dict(kind="file", id=index, title=file.name, text=file.text))
    if sum(len(r["text"]) for r in result) > 120000:
        raise HTTPException(413, "Choose fewer references or shorter documents.")
    return result
