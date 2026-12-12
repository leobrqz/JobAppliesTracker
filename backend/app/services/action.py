from datetime import datetime
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import case, func
from sqlalchemy.orm import Session, selectinload

from app.core.constants import normalize_action_priority, normalize_action_status
from app.models.action import Action, ActionChecklistItem
from app.models.contact import Contact
from app.schemas.action import (
    ActionCreate,
    ActionUpdate,
    ChecklistItemCreate,
    ChecklistItemUpdate,
)
from app.services.application import get_application, normalize_search


def get_action(db: Session, action_id: int) -> Action | None:
    return (
        db.query(Action)
        .options(selectinload(Action.checklist))
        .filter(Action.id == action_id)
        .first()
    )


def get_actions(
    db: Session,
    *,
    application_id: Optional[int] = None,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    overdue: bool = False,
    due_before: Optional[datetime] = None,
    due_after: Optional[datetime] = None,
    q: Optional[str] = None,
    limit: Optional[int] = None,
) -> list[Action]:
    query = db.query(Action).options(selectinload(Action.checklist))
    if application_id is not None:
        query = query.filter(Action.application_id == application_id)
    if status is not None:
        try:
            status = normalize_action_status(status)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        query = query.filter(Action.status == status)
    if priority is not None:
        try:
            priority = normalize_action_priority(priority)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        query = query.filter(Action.priority == priority)
    if overdue:
        query = query.filter(
            Action.status == "open",
            Action.due_at.is_not(None),
            Action.due_at < datetime.now(),
        )
    if due_before is not None:
        query = query.filter(Action.due_at.is_not(None), Action.due_at <= due_before)
    if due_after is not None:
        query = query.filter(Action.due_at.is_not(None), Action.due_at >= due_after)

    results = (
        query.order_by(
            case((Action.status == "open", 0), else_=1),
            Action.due_at.asc().nulls_last(),
            case((Action.priority == "high", 0), (Action.priority == "medium", 1), else_=2),
            Action.id.asc(),
        )
        .all()
    )

    if q and q.strip():
        needle = normalize_search(q)
        results = [
            action
            for action in results
            if needle
            in normalize_search(
                " ".join(
                    filter(
                        None,
                        [
                            action.title,
                            action.description or "",
                            action.status,
                            action.priority,
                            action.contact.name if action.contact else "",
                        ],
                    )
                )
            )
        ]

    if limit is not None:
        results = results[: max(limit, 0)]
    return results


def _require_application(db: Session, application_id: int) -> None:
    if get_application(db, application_id) is None:
        raise HTTPException(status_code=404, detail=f"application {application_id} not found")


def _require_contact(db: Session, application_id: int, contact_id: Optional[int]) -> None:
    if contact_id is None:
        return
    contact = db.query(Contact).filter(Contact.id == contact_id).first()
    if contact is None:
        raise HTTPException(status_code=404, detail=f"contact {contact_id} not found")
    if contact.application_id != application_id:
        raise HTTPException(
            status_code=400,
            detail="contact does not belong to this application",
        )


def create_action(db: Session, data: ActionCreate) -> Action:
    _require_application(db, data.application_id)
    _require_contact(db, data.application_id, data.contact_id)

    action = Action(
        application_id=data.application_id,
        contact_id=data.contact_id,
        title=data.title,
        description=data.description,
        status=data.status,
        priority=data.priority,
        due_at=data.due_at,
        remind_at=data.remind_at,
        completed_at=datetime.now() if data.status == "done" else None,
    )
    for index, label in enumerate(data.checklist or []):
        action.checklist.append(ActionChecklistItem(label=label, done=False, position=index))
    db.add(action)
    db.commit()
    db.refresh(action)
    return action


def update_action(db: Session, action_id: int, data: ActionUpdate) -> Action | None:
    action = get_action(db, action_id)
    if action is None:
        return None

    updates = data.model_dump(exclude_unset=True)
    final_application_id = updates.get("application_id", action.application_id)
    final_contact_id = updates.get("contact_id", action.contact_id)
    _require_application(db, final_application_id)
    _require_contact(db, final_application_id, final_contact_id)

    if "due_at" in updates or "remind_at" in updates:
        due_at = updates.get("due_at", action.due_at)
        remind_at = updates.get("remind_at", action.remind_at)
        if due_at is not None and remind_at is not None and remind_at > due_at:
            raise HTTPException(
                status_code=400,
                detail="remind_at must not be later than the deadline (due_at)",
            )

    if "status" in updates:
        new_status = updates["status"]
        if new_status == "done" and action.status != "done":
            updates["completed_at"] = datetime.now()
        elif new_status != "done":
            updates["completed_at"] = None

    for field, value in updates.items():
        setattr(action, field, value)
    db.commit()
    db.refresh(action)
    return action


def delete_action(db: Session, action_id: int) -> bool:
    action = get_action(db, action_id)
    if action is None:
        return False
    db.delete(action)
    db.commit()
    return True


# --------------------------------------------------------------------------- #
# Checklist items
# --------------------------------------------------------------------------- #


def _get_checklist_item(db: Session, action_id: int, item_id: int) -> ActionChecklistItem | None:
    return (
        db.query(ActionChecklistItem)
        .filter(
            ActionChecklistItem.id == item_id,
            ActionChecklistItem.action_id == action_id,
        )
        .first()
    )


def get_checklist(db: Session, action_id: int) -> list[ActionChecklistItem]:
    if get_action(db, action_id) is None:
        raise HTTPException(status_code=404, detail=f"action {action_id} not found")
    return (
        db.query(ActionChecklistItem)
        .filter(ActionChecklistItem.action_id == action_id)
        .order_by(ActionChecklistItem.position.asc(), ActionChecklistItem.id.asc())
        .all()
    )


def add_checklist_item(
    db: Session, action_id: int, data: ChecklistItemCreate
) -> ActionChecklistItem:
    action = get_action(db, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail=f"action {action_id} not found")
    position = data.position
    if position is None:
        position = (
            db.query(func.coalesce(func.max(ActionChecklistItem.position), -1))
            .filter(ActionChecklistItem.action_id == action_id)
            .scalar()
            + 1
        )
    item = ActionChecklistItem(
        action_id=action_id,
        label=data.label,
        done=data.done,
        position=position,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def update_checklist_item(
    db: Session,
    action_id: int,
    item_id: int,
    data: ChecklistItemUpdate,
) -> ActionChecklistItem | None:
    item = _get_checklist_item(db, action_id, item_id)
    if item is None:
        return None
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    db.commit()
    db.refresh(item)
    return item


def delete_checklist_item(db: Session, action_id: int, item_id: int) -> bool:
    item = _get_checklist_item(db, action_id, item_id)
    if item is None:
        return False
    db.delete(item)
    db.commit()
    return True
