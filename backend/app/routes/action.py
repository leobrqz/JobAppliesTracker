from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.action import (
    ActionCreate,
    ActionResponse,
    ActionUpdate,
    ChecklistItemCreate,
    ChecklistItemResponse,
    ChecklistItemUpdate,
)
from app.services import action as action_service

router = APIRouter(prefix="/api/actions", tags=["actions"])


@router.get("/", response_model=list[ActionResponse])
def list_actions(
    application_id: Optional[int] = None,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    overdue: bool = False,
    due_before: Optional[datetime] = None,
    due_after: Optional[datetime] = None,
    q: Optional[str] = None,
    limit: Optional[int] = None,
    db: Session = Depends(get_db),
) -> list[ActionResponse]:
    return action_service.get_actions(
        db,
        application_id=application_id,
        status=status,
        priority=priority,
        overdue=overdue,
        due_before=due_before,
        due_after=due_after,
        q=q,
        limit=limit,
    )


@router.post("/", response_model=ActionResponse, status_code=201)
def create_action(data: ActionCreate, db: Session = Depends(get_db)) -> ActionResponse:
    return action_service.create_action(db, data)


@router.get("/{action_id}", response_model=ActionResponse)
def get_action(action_id: int, db: Session = Depends(get_db)) -> ActionResponse:
    action = action_service.get_action(db, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return action


@router.patch("/{action_id}", response_model=ActionResponse)
def update_action(
    action_id: int, data: ActionUpdate, db: Session = Depends(get_db)
) -> ActionResponse:
    action = action_service.update_action(db, action_id, data)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return action


@router.delete("/{action_id}", status_code=204)
def delete_action(action_id: int, db: Session = Depends(get_db)) -> Response:
    if not action_service.delete_action(db, action_id):
        raise HTTPException(status_code=404, detail="Action not found")
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Checklist
# --------------------------------------------------------------------------- #


@router.get("/{action_id}/checklist", response_model=list[ChecklistItemResponse])
def list_checklist(
    action_id: int, db: Session = Depends(get_db)
) -> list[ChecklistItemResponse]:
    return action_service.get_checklist(db, action_id)


@router.post(
    "/{action_id}/checklist",
    response_model=ChecklistItemResponse,
    status_code=201,
)
def add_checklist_item(
    action_id: int, data: ChecklistItemCreate, db: Session = Depends(get_db)
) -> ChecklistItemResponse:
    return action_service.add_checklist_item(db, action_id, data)


@router.patch(
    "/{action_id}/checklist/{item_id}",
    response_model=ChecklistItemResponse,
)
def update_checklist_item(
    action_id: int,
    item_id: int,
    data: ChecklistItemUpdate,
    db: Session = Depends(get_db),
) -> ChecklistItemResponse:
    item = action_service.update_checklist_item(db, action_id, item_id, data)
    if item is None:
        raise HTTPException(status_code=404, detail="Checklist item not found")
    return item


@router.delete("/{action_id}/checklist/{item_id}", status_code=204)
def delete_checklist_item(
    action_id: int, item_id: int, db: Session = Depends(get_db)
) -> Response:
    if not action_service.delete_checklist_item(db, action_id, item_id):
        raise HTTPException(status_code=404, detail="Checklist item not found")
    return Response(status_code=204)
