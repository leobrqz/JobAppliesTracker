"""Browser extension pairing, health and local ATS matching.

Only two endpoints here are reachable by a paired extension: ``health`` and
``match``. The pairing endpoints are intentionally UI-only. All of them are
also guarded by the shared host/Origin checks in ``app.core.security``.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    create_extension_token,
    extension_pairing_status,
    require_extension_access,
    require_trusted_ui,
    revoke_extension_token,
)
from app.services import (
    profile_about_me as about_me_service,
    profile_data as profile_data_service,
    profile_education as education_service,
    profile_experience as experience_service,
    profile_skill as skill_service,
    resume as resume_service,
)
from app.services.resume_analysis import evidence, extract
from app.services.resume_limits import MAX_FILE

router = APIRouter(prefix="/api/extension", tags=["extension"])

MAX_JOB_DESCRIPTION = 50_000
MAX_PROFILE_TEXT = 100_000


class _TextOnlyHTML(HTMLParser):
    """Extract text from bounded, untrusted page markup without regex parsing."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _plain_job_text(value: str) -> str:
    parser = _TextOnlyHTML()
    parser.feed(value)
    parser.close()
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


class PairingStatusResponse(BaseModel):
    paired: bool
    persistence: Optional[Literal["system", "session"]] = None


class PairingTokenResponse(BaseModel):
    paired: bool
    token: str
    persistence: Literal["system", "session"]


class ExtensionHealthResponse(BaseModel):
    ok: bool
    paired: bool
    service: str


class MatchRequest(BaseModel):
    job_description: Optional[str] = Field(default=None, max_length=MAX_JOB_DESCRIPTION)
    description: Optional[str] = Field(default=None, max_length=MAX_JOB_DESCRIPTION)
    resume_id: Optional[int] = Field(default=None, ge=1)

    @model_validator(mode="after")
    def require_description(self) -> "MatchRequest":
        if not _description_text(self):
            raise ValueError("job_description or description is required")
        return self


def _description_text(data: MatchRequest) -> str:
    """Prefer a non-blank job_description, then the extension's description."""
    return (data.job_description or "").strip() or (data.description or "").strip()


class MatchResponse(BaseModel):
    score: int = Field(ge=0, le=100)
    coverage: int = Field(ge=0, le=100)
    matched: list[str]
    missing: list[str]
    matched_count: int
    total_terms: int
    source: Literal["resume", "profile"]
    resume_id: Optional[int]
    summary: str


def _profile_text(db: Session) -> str:
    parts: list[str] = []
    about = about_me_service.get_about_me(db)
    if about.description.strip():
        parts.append(about.description)

    for entry in profile_data_service.get_all_profile_data(db):
        parts.append(f"{entry.label}: {entry.value}")

    for entry in experience_service.get_all_experience_entries(db):
        heading = " ".join(value for value in (entry.job_title, entry.company) if value)
        details = " ".join(
            value for value in (entry.seniority, entry.summary) if value
        )
        parts.append(f"{heading}. {details}".strip())
        parts.extend(bullet.content for bullet in entry.bullets)

    for entry in education_service.get_all_education_entries(db):
        heading = " ".join(
            value
            for value in (entry.degree, entry.field_of_study, entry.institution)
            if value
        )
        parts.append(heading)
        if entry.description:
            parts.append(entry.description)
        parts.extend(highlight.content for highlight in entry.highlights)

    for group in skill_service.get_all_skill_groups(db):
        parts.append(group.name)
        if group.description:
            parts.append(group.description)
        parts.extend(
            " ".join(value for value in (item.name, item.level) if value)
            for item in group.items
        )

    return "\n".join(part.strip() for part in parts if part and part.strip())[
        :MAX_PROFILE_TEXT
    ]


def _resume_text(db: Session, resume_id: int) -> str:
    _resume, path = resume_service.get_resume_for_download(db, resume_id)
    if Path(path).stat().st_size > MAX_FILE:
        raise HTTPException(status_code=413, detail="Choose a resume file up to 10 MB")
    from app.services.resume_files import read_resume

    result = read_resume(Path(path).read_bytes())
    text = (result.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=422, detail="No readable text found in this resume")
    return text


def _unique(labels: list[str]) -> list[str]:
    seen: set[str] = set()
    values: list[str] = []
    for label in labels:
        key = label.casefold()
        if key not in seen:
            seen.add(key)
            values.append(label)
    return values


def _match_text(
    job_text: str, source_text: str, source: str, resume_id: int | None
) -> MatchResponse:
    terms = extract(job_text)
    if not terms:
        raise HTTPException(
            status_code=422,
            detail="Could not find comparable terms in the job description",
        )

    results = evidence(terms, source_text)
    matched = _unique([item["label"] for item in results if item["proof"]])
    missing = _unique([item["label"] for item in results if not item["proof"]])
    total_weight = sum(max(item["weight"], 1) for item in results)
    matched_weight = sum(
        max(item["weight"], 1) for item in results if item["proof"]
    )
    coverage = round(100 * matched_weight / total_weight) if total_weight else 0

    if missing:
        summary = (
            f"Matched {len(matched)} of {len(results)} terms. "
            f"Add evidence for {', '.join(missing[:3])}."
        )
    else:
        summary = f"Matched all {len(results)} detected terms."

    return MatchResponse(
        score=coverage,
        coverage=coverage,
        matched=matched[:50],
        missing=missing[:50],
        matched_count=len(matched),
        total_terms=len(results),
        source=source,
        resume_id=resume_id,
        summary=summary,
    )


@router.get("/pairing", response_model=PairingStatusResponse)
def get_pairing_status(
    _: None = Depends(require_trusted_ui),
) -> PairingStatusResponse:
    return PairingStatusResponse(**extension_pairing_status())


@router.post("/pairing", response_model=PairingTokenResponse)
def create_pairing(
    _: None = Depends(require_trusted_ui),
) -> PairingTokenResponse:
    return PairingTokenResponse(**create_extension_token())


@router.delete("/pairing", response_model=PairingStatusResponse)
def revoke_pairing(
    _: None = Depends(require_trusted_ui),
) -> PairingStatusResponse:
    if not revoke_extension_token():
        raise HTTPException(
            status_code=503,
            detail="Could not remove the saved pairing. Close other app windows and try again.",
        )
    return PairingStatusResponse(paired=False, persistence=None)


@router.get(
    "/health",
    response_model=ExtensionHealthResponse,
    dependencies=[Depends(require_extension_access)],
)
def extension_health() -> ExtensionHealthResponse:
    return ExtensionHealthResponse(
        ok=True, paired=True, service="JobAppliesTracker"
    )


@router.post(
    "/match",
    response_model=MatchResponse,
    dependencies=[Depends(require_extension_access)],
)
def match_job(data: MatchRequest, db: Session = Depends(get_db)) -> MatchResponse:
    job_text = _description_text(data)
    # Extension-extracted descriptions are sometimes HTML fragments. The
    # request model bounds the input before HTMLParser sees it.
    job_text = _plain_job_text(job_text)

    if data.resume_id is not None:
        source_text = _resume_text(db, data.resume_id)
        return _match_text(job_text, source_text, "resume", data.resume_id)

    source_text = _profile_text(db)
    if not source_text.strip():
        raise HTTPException(
            status_code=422,
            detail="Add profile details or choose a resume before matching",
        )
    return _match_text(job_text, source_text, "profile", None)
