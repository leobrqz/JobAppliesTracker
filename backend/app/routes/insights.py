from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services import insights as insights_service

router = APIRouter(prefix="/api/insights", tags=["insights"])

_MAX_QUERY = 80


@router.get("/overview")
def get_overview(
    resume_id: Optional[int] = Query(default=None, ge=1),
    platform_id: Optional[int] = Query(default=None, ge=1),
    seniority: Optional[str] = Query(default=None, max_length=60),
    technology: Optional[str] = Query(default=None, max_length=80),
    status: Optional[str] = Query(default=None, max_length=30),
    db: Session = Depends(get_db),
):
    return insights_service.overview(
        db,
        resume_id=resume_id,
        platform_id=platform_id,
        seniority=seniority,
        technology=technology,
        status=status,
    )


@router.get("/jobs/ranking")
def get_job_ranking(
    resume_id: Optional[int] = Query(default=None, ge=1),
    limit: int = Query(default=100, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return insights_service.compare_jobs(db, resume_id=resume_id, limit=limit)


@router.get("/jobs/{job_id}/match")
def get_job_match(
    job_id: int,
    resume_id: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
):
    if job_id < 1:
        raise HTTPException(status_code=422, detail="job_id must be a positive integer")
    return insights_service.match_job(db, job_id, resume_id=resume_id)
