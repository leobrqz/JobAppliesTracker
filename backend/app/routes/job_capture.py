from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.job_capture import (
    CapturedJobFields,
    DuplicateMatch,
    JobCapturePreviewResponse,
    JobCaptureRequest,
)
from app.services import job_capture as capture_service

router = APIRouter(prefix="/api/job-capture", tags=["job-capture"])


@router.post("/preview", response_model=JobCapturePreviewResponse)
def preview_job_capture(
    data: JobCaptureRequest, db: Session = Depends(get_db)
) -> JobCapturePreviewResponse:
    page, parsed, fields, duplicates = capture_service.preview_job(
        db,
        data.url,
        company=data.company,
        job_title=data.job_title,
        exclude_application_id=data.exclude_application_id,
    )
    return JobCapturePreviewResponse(
        url=capture_service.normalize_job_url(data.url),
        final_url=page.url,
        source=parsed.source,
        fields=CapturedJobFields(**fields),
        description=parsed.description,
        warnings=parsed.warnings,
        duplicates=duplicates,
    )


@router.get("/duplicates", response_model=list[DuplicateMatch])
def check_duplicates(
    url: Optional[str] = None,
    company: Optional[str] = None,
    job_title: Optional[str] = None,
    exclude_application_id: Optional[int] = None,
    db: Session = Depends(get_db),
) -> list[DuplicateMatch]:
    if not url and not (company and job_title):
        return []
    return capture_service.find_duplicates(
        db,
        url=url,
        company=company,
        job_title=job_title,
        exclude_application_id=exclude_application_id,
    )
