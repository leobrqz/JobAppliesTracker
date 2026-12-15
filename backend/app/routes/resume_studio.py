from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.services.resume_ai import Provider, providers, models
from app.services import canvas, knowledge
from app.services.resume_library import Version, save_version
from app.core.database import get_db
from app.models.application import Application
from app.services.resume import get_resume_for_download
from app.services.resume_analysis import analyze, concept, extract, Term
from app.services.resume_draft import language, profile_text, rewrite, tailor
from app.services.resume_limits import MAX_FILE, MAX_TEXT

router = APIRouter(prefix="/api/studio", tags=["resume studio"])


class Text(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    cv: str = Field(min_length=1, max_length=MAX_TEXT)


class Requirement(BaseModel):
    label: str = Field(min_length=1, max_length=90)
    weight: Literal[1, 2, 3]
    source: str = Field(default="", max_length=400)


class Review(Text):
    job: str = Field(min_length=2, max_length=100000)
    terms: list[Requirement] | None = Field(default=None, min_length=1, max_length=40)
    lang: Literal["auto", "pt", "en"] = "auto"
    role: str = Field(default="", max_length=255)
    company: str = Field(default="", max_length=255)
    extra: str = Field(default="", max_length=5000)

    def requirements(self):
        if self.terms is None:
            terms = extract(self.job)
        else:
            terms = list({concept(t.label): Term(t.label, t.weight, t.source) for t in self.terms}.values())
        if not terms:
            raise HTTPException(422, "Include the skills or qualifications for this job.")
        return terms

    def locale(self):
        return language(self.job) if self.lang == "auto" else self.lang


class CanvasInputs(Review):
    job: str = Field(default="", max_length=100000)

    def requirements(self):
        return super().requirements() if self.job or self.terms else []

    def locale(self):
        return language(self.cv) if not self.job and self.lang == "auto" else super().locale()


class Snapshot(canvas.Document):
    original: CanvasInputs


class Rewrite(CanvasInputs):
    fragment: bool = False
    provider: Provider
    instructions: str = Field(default="", max_length=2000)
    notes: list[knowledge.Revision] = Field(default_factory=list, max_length=8)
    suggest: bool = False
    model: str | None = Field(default=None, min_length=1, max_length=160)
    effort: str | None = Field(default=None, min_length=1, max_length=32)


class Export(Text):
    template: Literal["modern", "classic"]
    format: Literal["pdf", "docx"]


@router.get("/profile")
def from_profile(lang: Literal["pt", "en"], db: Session = Depends(get_db)):
    return {"text": profile_text(db, lang)}


@router.post("/models/{provider}")
def list_models(provider: Provider):
    return models(provider)


@router.post("/import")
def upload(file: UploadFile, provider: Provider | None = None, model: str | None = None, effort: str | None = None):
    from app.services.resume_files import read_resume

    return read_resume(file.file.read(MAX_FILE + 1), provider, model, effort)


@router.get("/import/{resume_id}")
def from_library(resume_id: int, db: Session = Depends(get_db)):
    from app.services.resume_files import read_resume

    return read_resume(_library_data(resume_id, db))


@router.post("/import/{resume_id}")
def scan_from_library(resume_id: int, provider: Provider, model: str | None = None,
                      effort: str | None = None, db: Session = Depends(get_db)):
    from app.services.resume_files import read_resume

    return read_resume(_library_data(resume_id, db), provider, model, effort)


def _library_data(resume_id: int, db: Session) -> bytes:
    _, path = get_resume_for_download(db, resume_id)
    with open(path, "rb") as file:
        return file.read(MAX_FILE + 1)


@router.post("/review")
def review(data: Review):
    terms = data.requirements()
    return {**analyze(terms, data.cv), "lang": data.locale(), "providers": providers()}


@router.post("/canvas/open")
def open_canvas(data: CanvasInputs):
    if data.job or data.terms:
        return review(data)
    return {"lang": data.locale(), "providers": providers(), "terms": []}


@router.post("/canvas/layout")
def layout(data: Export):
    from app.services.resume_files import export_document

    pages = []
    export_document(data.cv, data.template, "pdf", pages=pages)
    return pages


@router.post("/canvas/versions", status_code=201)
def checkpoint(data: Snapshot, db: Session = Depends(get_db)):
    return canvas.save(db, data)


@router.get("/canvas/versions")
def versions(document_id: UUID | None = None, db: Session = Depends(get_db)):
    return canvas.history(db, document_id)


@router.get("/canvas/versions/{version_id}")
def version(version_id: int, db: Session = Depends(get_db)):
    return canvas.read(db, version_id)


@router.post("/draft")
def draft(data: CanvasInputs):
    return tailor(data.cv, data.requirements(), data.locale(), data.role, data.company, data.extra)


@router.post("/context")
def context(data: CanvasInputs, db: Session = Depends(get_db)):
    return knowledge.relevant(db, data.role + " " + data.job, resume=True)


@router.post("/rewrite")
def edit_with_model(data: Rewrite, db: Session = Depends(get_db)):
    notes = knowledge.evidence(db, data.notes)
    db.rollback()
    return rewrite(data.cv, data.job, data.locale(), data.requirements(), data.provider,
                   data.role, data.company, data.model, data.effort, notes, data.suggest, data.instructions,
                   fragment=data.fragment)


@router.post("/save", status_code=201)
def save(data: Version, db: Session = Depends(get_db)):
    row = save_version(db, data)
    return {"id": row.id, "name": row.name, "job_id": data.job_id}


@router.post("/matches")
def matches(data: Text, db: Session = Depends(get_db)):
    jobs = db.query(Application).filter(Application.status == "saved", Application.archived_at.is_(None),
                                        Application.job_description.isnot(None)).order_by(Application.id.desc()).limit(100)
    results = []
    for job in jobs:
        terms = extract(job.job_description)
        if terms:
            report = analyze(terms, data.cv)
            results.append({"id": job.id, "coverage": report["coverage"]})
    return sorted(results, key=lambda r: -r["coverage"])


@router.post("/export")
def export(data: Export):
    from app.services.resume_files import export_document

    mime = "application/pdf" if data.format == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return Response(export_document(data.cv, data.template, data.format), media_type=mime,
                    headers={"Content-Disposition": f'attachment; filename="resume.{data.format}"', "Cache-Control": "no-store"})
