from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services import meta as meta_service

router = APIRouter(prefix="/api/meta", tags=["meta"])


@router.get("")
def get_meta(db: Session = Depends(get_db)) -> dict:
    return meta_service.get_meta(db)


@router.get("/stats")
def get_stats(db: Session = Depends(get_db)) -> dict:
    return meta_service.get_stats(db)
