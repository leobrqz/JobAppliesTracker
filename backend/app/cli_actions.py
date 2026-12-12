"""CLI commands for job actions (deadlines, reminders, checklists) and contacts.

Kept in its own module so ``app.cli`` and ``app.cli_resources`` stay readable.
Every function imports the backend lazily, after the CLI has set DATABASE_URL.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, time

from app.cli_support import EXIT_OK, EXIT_USAGE, fail, optional_text, parse_datetime, print_table


def _parse_deadline(value: str | None) -> datetime | None:
    """A date-only deadline means the end of that day, not its first minute."""
    parsed = parse_datetime(value)
    if parsed is None:
        return None
    if value is not None and len(value.strip()) == 10:
        return datetime.combine(parsed.date(), time(23, 59))
    return parsed


def _print_json_or_table(args, payload, headers, rows) -> None:
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, default=str))
        return
    print_table(headers, rows)


def _action_dict(action) -> dict:
    return {
        "id": action.id,
        "application_id": action.application_id,
        "contact_id": action.contact_id,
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


# --------------------------------------------------------------------------- #
# Actions
# --------------------------------------------------------------------------- #


def cmd_actions(args) -> int:
    from app.core.database import SessionLocal
    from app.services.action import get_actions

    with SessionLocal() as db:
        actions = get_actions(
            db,
            application_id=args.application_id,
            status=optional_text(args.status),
            priority=optional_text(args.priority),
            overdue=bool(args.overdue),
            due_before=parse_datetime(args.due_before),
            due_after=parse_datetime(args.due_after),
            q=optional_text(args.q),
            limit=args.limit,
        )
        payload = [_action_dict(action) for action in actions]
    _print_json_or_table(
        args,
        payload,
        ["id", "application", "status", "priority", "due", "remind", "checklist", "title"],
        [
            [
                item["id"],
                item["application_id"],
                item["status"],
                item["priority"],
                item["due_at"] or "",
                item["remind_at"] or "",
                _checklist_progress_text(item),
                item["title"],
            ]
            for item in payload
        ],
    )
    return EXIT_OK


def _checklist_progress_text(item: dict) -> str:
    total = len(item["checklist"])
    if total == 0:
        return ""
    done = sum(1 for entry in item["checklist"] if entry["done"])
    return f"{done}/{total}"


def cmd_action_add(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.action import ActionCreate
    from app.services.action import create_action
    from app.services.application import get_application

    data = ActionCreate(
        application_id=args.application_id,
        title=args.title.strip(),
        description=optional_text(args.description),
        status=args.status,
        priority=args.priority,
        due_at=_parse_deadline(args.due),
        remind_at=parse_datetime(args.remind),
        contact_id=args.contact_id,
        checklist=args.check,
    )
    with SessionLocal() as db:
        if get_application(db, data.application_id) is None:
            return fail(f"application {data.application_id} not found", as_json=args.json)
        action = create_action(db, data)
        payload = _action_dict(action)
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items() if k != "checklist"])
    if not args.json and payload["checklist"]:
        print_table(
            ["#", "done", "label"],
            [[index + 1, "yes" if item["done"] else "no", item["label"]] for index, item in enumerate(payload["checklist"])],
        )
    return EXIT_OK


def cmd_action_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.action import ActionUpdate
    from app.services.action import get_action, update_action

    updates: dict = {}
    if args.title is not None:
        updates["title"] = args.title.strip()
    if args.description is not None:
        updates["description"] = optional_text(args.description)
    if args.status is not None:
        updates["status"] = args.status
    if args.priority is not None:
        updates["priority"] = args.priority
    if args.clear_due:
        updates["due_at"] = None
    elif args.due is not None:
        updates["due_at"] = _parse_deadline(args.due)
    if args.clear_remind:
        updates["remind_at"] = None
    elif args.remind is not None:
        updates["remind_at"] = parse_datetime(args.remind)
    if args.clear_contact:
        updates["contact_id"] = None
    elif args.contact_id is not None:
        updates["contact_id"] = args.contact_id
    if not updates:
        return fail("nothing to update", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if get_action(db, args.id) is None:
            return fail(f"action {args.id} not found", as_json=args.json)
        action = update_action(db, args.id, ActionUpdate(**updates))
        payload = _action_dict(action)
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items() if k != "checklist"])
    return EXIT_OK


def cmd_action_done(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.action import ActionUpdate
    from app.services.action import get_action, update_action

    with SessionLocal() as db:
        if get_action(db, args.id) is None:
            return fail(f"action {args.id} not found", as_json=args.json)
        action = update_action(db, args.id, ActionUpdate(status="done"))
        payload = _action_dict(action)
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items() if k != "checklist"])
    return EXIT_OK


def cmd_action_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.action import delete_action

    if not args.yes:
        return fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if not delete_action(db, args.id):
            return fail(f"action {args.id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"id": args.id, "deleted": True}))
    else:
        print(f"action {args.id} deleted")
    return EXIT_OK


# --------------------------------------------------------------------------- #
# Checklists
# --------------------------------------------------------------------------- #


def cmd_checklist(args) -> int:
    from app.core.database import SessionLocal
    from app.services.action import get_checklist

    with SessionLocal() as db:
        items = get_checklist(db, args.action_id)
        payload = [
            {"id": item.id, "label": item.label, "done": item.done, "position": item.position}
            for item in items
        ]
    _print_json_or_table(
        args,
        payload,
        ["id", "done", "position", "label"],
        [[item["id"], "yes" if item["done"] else "no", item["position"], item["label"]] for item in payload],
    )
    return EXIT_OK


def cmd_checklist_add(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.action import ChecklistItemCreate
    from app.services.action import add_checklist_item

    data = ChecklistItemCreate(label=args.label, done=bool(args.done), position=args.position)
    with SessionLocal() as db:
        item = add_checklist_item(db, args.action_id, data)
        payload = {"id": item.id, "action_id": item.action_id, "label": item.label, "done": item.done, "position": item.position}
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_checklist_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.action import ChecklistItemUpdate
    from app.services.action import get_checklist, update_checklist_item

    updates: dict = {}
    if args.label is not None:
        updates["label"] = args.label.strip()
    if args.done is not None:
        updates["done"] = bool(args.done)
    if args.position is not None:
        updates["position"] = args.position
    if not updates:
        return fail("nothing to update", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        item = update_checklist_item(db, args.action_id, args.item_id, ChecklistItemUpdate(**updates))
        if item is None:
            return fail(f"checklist item {args.item_id} not found", as_json=args.json)
        payload = {"id": item.id, "action_id": item.action_id, "label": item.label, "done": item.done, "position": item.position}
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_checklist_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.action import delete_checklist_item

    if not args.yes:
        return fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if not delete_checklist_item(db, args.action_id, args.item_id):
            return fail(f"checklist item {args.item_id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"action_id": args.action_id, "id": args.item_id, "deleted": True}))
    else:
        print(f"checklist item {args.item_id} deleted")
    return EXIT_OK


# --------------------------------------------------------------------------- #
# Contacts
# --------------------------------------------------------------------------- #


def cmd_contacts(args) -> int:
    from app.core.database import SessionLocal
    from app.services.contact import get_contacts

    with SessionLocal() as db:
        contacts = get_contacts(
            db,
            application_id=args.application_id,
            q=optional_text(args.q),
            limit=args.limit,
        )
        payload = [_contact_dict(contact) for contact in contacts]
    _print_json_or_table(
        args,
        payload,
        ["id", "application", "name", "role", "email", "phone"],
        [[item["id"], item["application_id"], item["name"], item["role"] or "", item["email"] or "", item["phone"] or ""] for item in payload],
    )
    return EXIT_OK


def cmd_contact_add(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.contact import ContactCreate
    from app.services.contact import create_contact

    data = ContactCreate(
        application_id=args.application_id,
        name=args.name.strip(),
        role=optional_text(args.role),
        email=optional_text(args.email),
        phone=optional_text(args.phone),
        linkedin_url=optional_text(args.linkedin),
        notes=optional_text(args.notes),
    )
    with SessionLocal() as db:
        contact = create_contact(db, data)
        payload = _contact_dict(contact)
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_contact_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.contact import ContactUpdate
    from app.services.contact import get_contact, update_contact

    updates: dict = {}
    if args.name is not None:
        updates["name"] = args.name.strip()
    if args.role is not None:
        updates["role"] = optional_text(args.role)
    if args.email is not None:
        updates["email"] = optional_text(args.email)
    if args.phone is not None:
        updates["phone"] = optional_text(args.phone)
    if args.linkedin is not None:
        updates["linkedin_url"] = optional_text(args.linkedin)
    if args.notes is not None:
        updates["notes"] = optional_text(args.notes)
    if not updates:
        return fail("nothing to update", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if get_contact(db, args.id) is None:
            return fail(f"contact {args.id} not found", as_json=args.json)
        contact = update_contact(db, args.id, ContactUpdate(**updates))
        payload = _contact_dict(contact)
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_contact_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.contact import delete_contact

    if not args.yes:
        return fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if not delete_contact(db, args.id):
            return fail(f"contact {args.id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"id": args.id, "deleted": True}))
    else:
        print(f"contact {args.id} deleted")
    return EXIT_OK


def register(sub, with_common) -> None:
    actions = with_common(sub.add_parser("actions", help="list job actions, deadlines and reminders"))
    actions.add_argument("--application-id", type=int)
    actions.add_argument("--status", help="open | done | cancelled")
    actions.add_argument("--priority", help="low | medium | high")
    actions.add_argument("--overdue", action="store_true")
    actions.add_argument("--due-before")
    actions.add_argument("--due-after")
    actions.add_argument("--q", help="search title, description, priority or contact")
    actions.add_argument("--limit", type=int)
    actions.set_defaults(func=cmd_actions)

    action_add = with_common(sub.add_parser("action-add", help="add a job action with deadline/reminder"))
    action_add.add_argument("--application-id", type=int, required=True)
    action_add.add_argument("--title", required=True)
    action_add.add_argument("--description")
    action_add.add_argument("--due", help="deadline: YYYY-MM-DD or ISO 8601")
    action_add.add_argument("--remind", help="reminder: ISO 8601 (not after --due)")
    action_add.add_argument("--status", default="open")
    action_add.add_argument("--priority", default="medium")
    action_add.add_argument("--contact-id", type=int)
    action_add.add_argument("--check", action="append", help="checklist item (repeatable)")
    action_add.set_defaults(func=cmd_action_add)

    action_edit = with_common(sub.add_parser("action-edit", help="edit a job action"))
    action_edit.add_argument("id", type=int)
    action_edit.add_argument("--title")
    action_edit.add_argument("--description")
    action_edit.add_argument("--due")
    action_edit.add_argument("--clear-due", action="store_true")
    action_edit.add_argument("--remind")
    action_edit.add_argument("--clear-remind", action="store_true")
    action_edit.add_argument("--status")
    action_edit.add_argument("--priority")
    action_edit.add_argument("--contact-id", type=int)
    action_edit.add_argument("--clear-contact", action="store_true")
    action_edit.set_defaults(func=cmd_action_edit)

    action_done = with_common(sub.add_parser("action-done", help="mark a job action as done"))
    action_done.add_argument("id", type=int)
    action_done.set_defaults(func=cmd_action_done)

    action_rm = with_common(sub.add_parser("action-rm", help="delete a job action and its checklist"))
    action_rm.add_argument("id", type=int)
    action_rm.add_argument("--yes", action="store_true")
    action_rm.set_defaults(func=cmd_action_rm)

    checklist = with_common(sub.add_parser("checklist", help="list an action checklist"))
    checklist.add_argument("action_id", type=int)
    checklist.set_defaults(func=cmd_checklist)

    checklist_add = with_common(sub.add_parser("checklist-add", help="add a checklist item"))
    checklist_add.add_argument("action_id", type=int)
    checklist_add.add_argument("--label", required=True)
    checklist_add.add_argument("--done", action="store_true")
    checklist_add.add_argument("--position", type=int)
    checklist_add.set_defaults(func=cmd_checklist_add)

    checklist_edit = with_common(sub.add_parser("checklist-edit", help="rename, tick or reposition a checklist item"))
    checklist_edit.add_argument("action_id", type=int)
    checklist_edit.add_argument("item_id", type=int)
    checklist_edit.add_argument("--label")
    checklist_edit.add_argument("--done", dest="done", action=argparse.BooleanOptionalAction, default=None)
    checklist_edit.add_argument("--position", type=int)
    checklist_edit.set_defaults(func=cmd_checklist_edit)

    checklist_rm = with_common(sub.add_parser("checklist-rm", help="delete a checklist item"))
    checklist_rm.add_argument("action_id", type=int)
    checklist_rm.add_argument("item_id", type=int)
    checklist_rm.add_argument("--yes", action="store_true")
    checklist_rm.set_defaults(func=cmd_checklist_rm)

    contacts = with_common(sub.add_parser("contacts", help="list job contacts"))
    contacts.add_argument("--application-id", type=int)
    contacts.add_argument("--q")
    contacts.add_argument("--limit", type=int)
    contacts.set_defaults(func=cmd_contacts)

    contact_add = with_common(sub.add_parser("contact-add", help="add a contact to an application"))
    contact_add.add_argument("--application-id", type=int, required=True)
    contact_add.add_argument("--name", required=True)
    contact_add.add_argument("--role", help="e.g. recruiter, hiring manager")
    contact_add.add_argument("--email")
    contact_add.add_argument("--phone")
    contact_add.add_argument("--linkedin", help="https://... profile URL")
    contact_add.add_argument("--notes")
    contact_add.set_defaults(func=cmd_contact_add)

    contact_edit = with_common(sub.add_parser("contact-edit", help="edit a job contact"))
    contact_edit.add_argument("id", type=int)
    contact_edit.add_argument("--name")
    contact_edit.add_argument("--role")
    contact_edit.add_argument("--email")
    contact_edit.add_argument("--phone")
    contact_edit.add_argument("--linkedin")
    contact_edit.add_argument("--notes")
    contact_edit.set_defaults(func=cmd_contact_edit)

    contact_rm = with_common(sub.add_parser("contact-rm", help="delete a job contact"))
    contact_rm.add_argument("id", type=int)
    contact_rm.add_argument("--yes", action="store_true")
    contact_rm.set_defaults(func=cmd_contact_rm)
