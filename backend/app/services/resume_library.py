"""Explicit resume sharing, immutable exports and application links."""
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.resume import Resume
from app.services.resume import get_resume_for_download, upload_resume
from app.services.resume_limits import MAX_FILE, MAX_TEXT


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=160)
    cv: str = Field(min_length=1, max_length=MAX_TEXT)
    template: Literal["modern", "classic"] = "modern"
    format: Literal["pdf", "docx"] = "pdf"
    job_id: int | None = Field(default=None, gt=0)
    previous_id: int | None = Field(default=None, gt=0)


def catalog(db: Session):
    return [{"id": r.id, "name": r.name} for r in db.query(Resume.id, Resume.name)
            .filter(Resume.archived_at.is_(None)).order_by(Resume.id.desc())]


def shared_text(db: Session, resume_id: int):
    from app.services.resume_files import read_resume

    resume, path = get_resume_for_download(db, resume_id)
    with open(path, "rb") as stream:
        result = read_resume(stream.read(MAX_FILE + 1))
    if "text" not in result:
        raise HTTPException(422, "Scanned resume. Open it in Resume studio, review the scan and save a text version first.")
    return {"id": resume.id, "name": resume.name, "text": result["text"]}


def save_version(db: Session, data: Version, *, before_commit=None):
    from app.services.resume_files import export_document

    content = export_document(data.cv, data.template, data.format)
    job = None
    if data.job_id:
        # Acquire the SQLite write lock and compare the prior link before replacing it.
        matched = db.query(Application).filter_by(
            id=data.job_id, archived_at=None, resume_id=data.previous_id
        ).update({Application.updated_at: Application.updated_at})
        if not matched:
            raise HTTPException(409, "The job or its linked resume changed. Reopen Save and check the current link.")
        job = db.get(Application, data.job_id, populate_existing=True)
    base = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "-", re.sub(r"(?i)\.(pdf|docx)$", "", data.name)).strip(" .")
    if not base:
        raise HTTPException(422, "Enter a resume name.")
    names = {name.casefold() for (name,) in db.query(Resume.name)}
    name = f"{base}.{data.format}"
    version = 1
    while name.casefold() in names:
        version += 1
        name = f"{base} ({version}).{data.format}"
    return upload_resume(db, name, None, content, application=job, before_commit=before_commit)
