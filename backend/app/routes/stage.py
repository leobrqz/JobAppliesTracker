from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.stage import StageCreate, StageReorder, StageResponse, StageUpdate
from app.services import stage as stage_service

router = APIRouter(prefix="/api/meta/stages", tags=["stages"])


def _stage_payload(db: Session, stage) -> dict:
    counts = {row["name"]: row["count"] for row in stage_service.get_stage_counts(db)}
    return {
        "id": stage.id,
        "name": stage.name,
        "position": stage.position,
        "count": counts.get(stage.name, 0),
    }


@router.get("", response_model=list[StageResponse])
def list_stages(db: Session = Depends(get_db)) -> list[dict]:
    counts = {row["name"]: row["count"] for row in stage_service.get_stage_counts(db)}
    return [
        {
            "id": stage.id,
            "name": stage.name,
            "position": stage.position,
            "count": counts.get(stage.name, 0),
        }
        for stage in stage_service.list_stages(db)
    ]


@router.post("", response_model=StageResponse, status_code=201)
def create_stage(data: StageCreate, db: Session = Depends(get_db)) -> dict:
    return _stage_payload(db, stage_service.create_stage(db, data.name))


@router.put("/order", response_model=list[StageResponse])
def reorder_stages(data: StageReorder, db: Session = Depends(get_db)) -> list[dict]:
    counts = {row["name"]: row["count"] for row in stage_service.get_stage_counts(db)}
    return [
        {
            "id": stage.id,
            "name": stage.name,
            "position": stage.position,
            "count": counts.get(stage.name, 0),
        }
        for stage in stage_service.reorder_stages(db, data.ids)
    ]


@router.patch("/{stage_id}", response_model=StageResponse)
def update_stage(stage_id: int, data: StageUpdate, db: Session = Depends(get_db)) -> dict:
    return _stage_payload(db, stage_service.update_stage(db, stage_id, name=data.name, position=data.position))


@router.delete("/{stage_id}", status_code=204)
def delete_stage(stage_id: int, db: Session = Depends(get_db)) -> Response:
    if not stage_service.delete_stage(db, stage_id):
        raise HTTPException(status_code=404, detail="Stage not found")
    return Response(status_code=204)
