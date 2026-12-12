"""MCP tools for job actions (deadlines, reminders, checklists) and contacts.

Imported by ``app.mcp_server`` so the stdio server exposes these next to the
application tools while the main module stays readable.
"""

from __future__ import annotations

from datetime import datetime, time
from typing import Annotated, Optional

from pydantic import Field


def _parse_deadline(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    text = value.strip()
    parsed = datetime.fromisoformat(text)
    if len(text) == 10:
        return datetime.combine(parsed.date(), time(23, 59))
    return parsed


def _action_dict(action) -> dict:
    return {
        "id": action.id,
        "application_id": action.application_id,
        "contact_id": action.contact_id,
        "contact": (
            {
                "id": action.contact.id,
                "name": action.contact.name,
                "role": action.contact.role,
                "email": action.contact.email,
                "phone": action.contact.phone,
            }
            if action.contact is not None
            else None
        ),
        "title": action.title,
        "description": action.description,
        "status": action.status,
        "priority": action.priority,
        "due_at": action.due_at.isoformat() if action.due_at else None,
        "remind_at": action.remind_at.isoformat() if action.remind_at else None,
        "completed_at": action.completed_at.isoformat() if action.completed_at else None,
        "checklist": [
            {
                "id": item.id,
                "label": item.label,
                "done": item.done,
                "position": item.position,
            }
            for item in action.checklist
        ],
        "created_at": action.created_at.isoformat(),
        "updated_at": action.updated_at.isoformat(),
    }


def _checklist_dict(item) -> dict:
    return {
        "id": item.id,
        "action_id": item.action_id,
        "label": item.label,
        "done": item.done,
        "position": item.position,
    }


def _contact_dict(contact) -> dict:
    return {
        "id": contact.id,
        "application_id": contact.application_id,
        "name": contact.name,
        "role": contact.role,
        "email": contact.email,
        "phone": contact.phone,
        "linkedin_url": contact.linkedin_url,
        "notes": contact.notes,
        "created_at": contact.created_at.isoformat(),
        "updated_at": contact.updated_at.isoformat(),
    }


def register(mcp, session_factory, expected_errors) -> None:
    """Attach the action/contact tools to an ``MCPServer`` instance."""

    @mcp.tool()
    @expected_errors
    def list_actions(
        application_id: Annotated[Optional[int], Field(description="Only actions for this application")] = None,
        status: Annotated[Optional[str], Field(description="open, done or cancelled")] = None,
        priority: Annotated[Optional[str], Field(description="low, medium or high")] = None,
        overdue: Annotated[bool, Field(description="Only open actions past their deadline")] = False,
        due_before: Annotated[Optional[str], Field(description="Deadline on or before this ISO date/time")] = None,
        due_after: Annotated[Optional[str], Field(description="Deadline on or after this ISO date/time")] = None,
        query: Annotated[Optional[str], Field(description="Search title, description, priority or contact")] = None,
        limit: Annotated[Optional[int], Field(description="Maximum rows to return", ge=1, le=200)] = None,
    ) -> list[dict]:
        """List job actions with deadline, reminder and checklist progress."""
        from app.services.action import get_actions

        with session_factory() as db:
            actions = get_actions(
                db,
                application_id=application_id,
                status=status,
                priority=priority,
                overdue=overdue,
                due_before=datetime.fromisoformat(due_before) if due_before else None,
                due_after=datetime.fromisoformat(due_after) if due_after else None,
                q=query,
                limit=limit,
            )
            return [_action_dict(action) for action in actions]

    @mcp.tool()
    @expected_errors
    def get_action(
        action_id: Annotated[int, Field(description="Action id", ge=1)],
    ) -> dict:
        """Read one action, including its checklist and linked contact."""
        from app.services.action import get_action as get

        with session_factory() as db:
            action = get(db, action_id)
            if action is None:
                raise ValueError(f"action {action_id} not found")
            return _action_dict(action)

    @mcp.tool()
    @expected_errors
    def create_action(
        application_id: Annotated[int, Field(description="Application the action belongs to", ge=1)],
        title: Annotated[str, Field(description="What needs to be done")],
        description: Annotated[Optional[str], Field(description="Free-form details")] = None,
        due_at: Annotated[Optional[str], Field(description="Deadline, YYYY-MM-DD or ISO 8601")] = None,
        remind_at: Annotated[Optional[str], Field(description="Reminder time, ISO 8601; not after the deadline")] = None,
        priority: Annotated[str, Field(description="low, medium or high")] = "medium",
        status: Annotated[str, Field(description="open, done or cancelled")] = "open",
        contact_id: Annotated[Optional[int], Field(description="Linked contact id")] = None,
        checklist: Annotated[Optional[list[str]], Field(description="Initial checklist items")] = None,
    ) -> dict:
        """Create a job action (task) with an optional deadline, reminder and checklist."""
        from app.schemas.action import ActionCreate
        from app.services.action import create_action as create

        data = ActionCreate(
            application_id=application_id,
            title=title,
            description=description,
            due_at=_parse_deadline(due_at),
            remind_at=datetime.fromisoformat(remind_at) if remind_at else None,
            priority=priority,
            status=status,
            contact_id=contact_id,
            checklist=checklist,
        )
        with session_factory() as db:
            return _action_dict(create(db, data))

    @mcp.tool()
    @expected_errors
    def update_action(
        action_id: Annotated[int, Field(description="Action id", ge=1)],
        title: Annotated[Optional[str], Field(description="New title")] = None,
        description: Annotated[Optional[str], Field(description="New description")] = None,
        due_at: Annotated[Optional[str], Field(description="New deadline, YYYY-MM-DD or ISO 8601")] = None,
        clear_due: Annotated[bool, Field(description="Remove the deadline")] = False,
        remind_at: Annotated[Optional[str], Field(description="New reminder time, ISO 8601")] = None,
        clear_remind: Annotated[bool, Field(description="Remove the reminder")] = False,
        priority: Annotated[Optional[str], Field(description="low, medium or high")] = None,
        status: Annotated[Optional[str], Field(description="open, done or cancelled")] = None,
        contact_id: Annotated[Optional[int], Field(description="New linked contact")] = None,
        clear_contact: Annotated[bool, Field(description="Remove the contact link")] = False,
    ) -> dict:
        """Update an action. Setting status=done records the completion time."""
        from app.schemas.action import ActionUpdate
        from app.services.action import update_action as update

        updates: dict = {}
        if title is not None:
            updates["title"] = title
        if description is not None:
            updates["description"] = description
        if clear_due:
            updates["due_at"] = None
        elif due_at is not None:
            updates["due_at"] = _parse_deadline(due_at)
        if clear_remind:
            updates["remind_at"] = None
        elif remind_at is not None:
            updates["remind_at"] = datetime.fromisoformat(remind_at)
        if priority is not None:
            updates["priority"] = priority
        if status is not None:
            updates["status"] = status
        if clear_contact:
            updates["contact_id"] = None
        elif contact_id is not None:
            updates["contact_id"] = contact_id
        if not updates:
            raise ValueError("nothing to update")
        with session_factory() as db:
            action = update(db, action_id, ActionUpdate(**updates))
            if action is None:
                raise ValueError(f"action {action_id} not found")
            return _action_dict(action)

    @mcp.tool()
    @expected_errors
    def delete_action(
        action_id: Annotated[int, Field(description="Action id", ge=1)],
        confirm: Annotated[bool, Field(description="Must be true")] = False,
    ) -> dict:
        """Delete an action and its checklist."""
        from app.services.action import delete_action as delete

        if not confirm:
            raise ValueError("pass confirm=true to delete")
        with session_factory() as db:
            if not delete(db, action_id):
                raise ValueError(f"action {action_id} not found")
            return {"id": action_id, "deleted": True}

    @mcp.tool()
    @expected_errors
    def add_checklist_item(
        action_id: Annotated[int, Field(description="Action id", ge=1)],
        label: Annotated[str, Field(description="Checklist item text")],
        done: Annotated[bool, Field(description="Start already checked")] = False,
        position: Annotated[Optional[int], Field(description="Zero-based position; appended when omitted", ge=0)] = None,
    ) -> dict:
        """Append a checklist item to an action."""
        from app.schemas.action import ChecklistItemCreate
        from app.services.action import add_checklist_item as add

        with session_factory() as db:
            return _checklist_dict(add(db, action_id, ChecklistItemCreate(label=label, done=done, position=position)))

    @mcp.tool()
    @expected_errors
    def update_checklist_item(
        action_id: Annotated[int, Field(description="Action id", ge=1)],
        item_id: Annotated[int, Field(description="Checklist item id", ge=1)],
        label: Annotated[Optional[str], Field(description="New text")] = None,
        done: Annotated[Optional[bool], Field(description="Checked state")] = None,
        position: Annotated[Optional[int], Field(description="New zero-based position", ge=0)] = None,
    ) -> dict:
        """Rename, tick or reposition a checklist item."""
        from app.schemas.action import ChecklistItemUpdate
        from app.services.action import update_checklist_item as update

        updates: dict = {}
        if label is not None:
            updates["label"] = label
        if done is not None:
            updates["done"] = done
        if position is not None:
            updates["position"] = position
        if not updates:
            raise ValueError("nothing to update")
        with session_factory() as db:
            item = update(db, action_id, item_id, ChecklistItemUpdate(**updates))
            if item is None:
                raise ValueError(f"checklist item {item_id} not found")
            return _checklist_dict(item)

    @mcp.tool()
    @expected_errors
    def delete_checklist_item(
        action_id: Annotated[int, Field(description="Action id", ge=1)],
        item_id: Annotated[int, Field(description="Checklist item id", ge=1)],
        confirm: Annotated[bool, Field(description="Must be true")] = False,
    ) -> dict:
        """Delete a checklist item."""
        from app.services.action import delete_checklist_item as delete

        if not confirm:
            raise ValueError("pass confirm=true to delete")
        with session_factory() as db:
            if not delete(db, action_id, item_id):
                raise ValueError(f"checklist item {item_id} not found")
            return {"action_id": action_id, "id": item_id, "deleted": True}

    @mcp.tool()
    @expected_errors
    def list_contacts(
        application_id: Annotated[Optional[int], Field(description="Only contacts for this application")] = None,
        query: Annotated[Optional[str], Field(description="Search name, role, email, phone or notes")] = None,
        limit: Annotated[Optional[int], Field(description="Maximum rows", ge=1, le=200)] = None,
    ) -> list[dict]:
        """List recruiters and other contacts tied to applications."""
        from app.services.contact import get_contacts

        with session_factory() as db:
            return [
                _contact_dict(contact)
                for contact in get_contacts(db, application_id=application_id, q=query, limit=limit)
            ]

    @mcp.tool()
    @expected_errors
    def create_contact(
        application_id: Annotated[int, Field(description="Application the contact belongs to", ge=1)],
        name: Annotated[str, Field(description="Person's name")],
        role: Annotated[Optional[str], Field(description="e.g. recruiter, hiring manager")] = None,
        email: Annotated[Optional[str], Field(description="Email address")] = None,
        phone: Annotated[Optional[str], Field(description="Phone number")] = None,
        linkedin_url: Annotated[Optional[str], Field(description="Profile URL (http/https)")] = None,
        notes: Annotated[Optional[str], Field(description="Free-form notes")] = None,
    ) -> dict:
        """Create a contact for a job application."""
        from app.schemas.contact import ContactCreate
        from app.services.contact import create_contact as create

        with session_factory() as db:
            return _contact_dict(
                create(
                    db,
                    ContactCreate(
                        application_id=application_id,
                        name=name,
                        role=role,
                        email=email,
                        phone=phone,
                        linkedin_url=linkedin_url,
                        notes=notes,
                    ),
                )
            )

    @mcp.tool()
    @expected_errors
    def update_contact(
        contact_id: Annotated[int, Field(description="Contact id", ge=1)],
        name: Annotated[Optional[str], Field(description="New name")] = None,
        role: Annotated[Optional[str], Field(description="New role")] = None,
        email: Annotated[Optional[str], Field(description="New email")] = None,
        phone: Annotated[Optional[str], Field(description="New phone")] = None,
        linkedin_url: Annotated[Optional[str], Field(description="New profile URL (http/https)")] = None,
        notes: Annotated[Optional[str], Field(description="New notes")] = None,
    ) -> dict:
        """Update a contact. Empty strings clear optional fields."""
        from app.schemas.contact import ContactUpdate
        from app.services.contact import update_contact as update

        updates: dict = {}
        for key, value in {
            "name": name,
            "role": role,
            "email": email,
            "phone": phone,
            "linkedin_url": linkedin_url,
            "notes": notes,
        }.items():
            if value is not None:
                updates[key] = value
        if not updates:
            raise ValueError("nothing to update")
        with session_factory() as db:
            contact = update(db, contact_id, ContactUpdate(**updates))
            if contact is None:
                raise ValueError(f"contact {contact_id} not found")
            return _contact_dict(contact)

    @mcp.tool()
    @expected_errors
    def delete_contact(
        contact_id: Annotated[int, Field(description="Contact id", ge=1)],
        confirm: Annotated[bool, Field(description="Must be true")] = False,
    ) -> dict:
        """Delete a contact. Actions linked to it keep their other fields."""
        from app.services.contact import delete_contact as delete

        if not confirm:
            raise ValueError("pass confirm=true to delete")
        with session_factory() as db:
            if not delete(db, contact_id):
                raise ValueError(f"contact {contact_id} not found")
            return {"id": contact_id, "deleted": True}
