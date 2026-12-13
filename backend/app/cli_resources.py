"""CLI commands for companies, platforms, appointments and resumes.

Kept separate from ``app.cli`` so the main module stays readable. Every
function imports the backend lazily, after the CLI has set DATABASE_URL.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.cli_support import EXIT_OK, EXIT_USAGE, fail, optional_text, parse_datetime, print_table, write_json
from app.core.constants import MAX_RESUME_BYTES


def _print_json_or_table(args, payload, headers, rows) -> None:
    if args.json:
        write_json(payload)
        return
    print_table(headers, rows)


# --------------------------------------------------------------------------- #
# Application stage history
# --------------------------------------------------------------------------- #


def _history_dict(entry) -> dict:
    return {
        "id": entry.id,
        "application_id": entry.application_id,
        "stage": entry.stage,
        "date": entry.date.isoformat(),
        "notes": entry.notes,
    }


def cmd_history(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application_history import get_history

    with SessionLocal() as db:
        payload = [_history_dict(entry) for entry in get_history(db, args.application_id)]
    _print_json_or_table(
        args,
        payload,
        ["id", "date", "stage", "notes"],
        [[item["id"], item["date"], item["stage"], item["notes"] or ""] for item in payload],
    )
    return EXIT_OK


def cmd_history_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.application_history import ApplicationHistoryUpdate
    from app.services.application_history import update_history_entry

    updates = {}
    if args.stage is not None:
        updates["stage"] = args.stage
    if args.date is not None:
        updates["date"] = parse_datetime(args.date)
    if args.notes is not None:
        updates["notes"] = optional_text(args.notes)
    if not updates:
        return fail("nothing to update", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        entry = update_history_entry(db, args.application_id, args.history_id, ApplicationHistoryUpdate(**updates))
        payload = _history_dict(entry)
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_history_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application_history import delete_history_entry

    if not args.yes:
        return fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        delete_history_entry(db, args.application_id, args.history_id)
    if args.json:
        print(json.dumps({"application_id": args.application_id, "history_id": args.history_id, "deleted": True}))
    else:
        print(f"history entry {args.history_id} deleted")
    return EXIT_OK


# --------------------------------------------------------------------------- #
# Pipeline stages
# --------------------------------------------------------------------------- #


def _stage_dict(stage, counts: dict[str, int]) -> dict:
    return {
        "id": stage.id,
        "name": stage.name,
        "position": stage.position,
        "count": counts.get(stage.name, 0),
    }


def cmd_stage_add(args) -> int:
    from app.core.database import SessionLocal
    from app.services.stage import create_stage, get_stage_counts

    with SessionLocal() as db:
        stage = create_stage(db, args.name)
        counts = {row["name"]: row["count"] for row in get_stage_counts(db)}
        payload = _stage_dict(stage, counts)
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_stage_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.services.stage import get_stage_counts, update_stage

    if args.name is None and args.position is None:
        return fail("nothing to update", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        stage = update_stage(db, args.id, name=args.name, position=args.position)
        counts = {row["name"]: row["count"] for row in get_stage_counts(db)}
        payload = _stage_dict(stage, counts)
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_stage_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.stage import delete_stage

    if not args.yes:
        return fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if not delete_stage(db, args.id):
            return fail(f"stage {args.id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"id": args.id, "deleted": True}))
    else:
        print(f"stage {args.id} deleted")
    return EXIT_OK


def cmd_stage_order(args) -> int:
    from app.core.database import SessionLocal
    from app.services.stage import get_stage_counts, reorder_stages

    with SessionLocal() as db:
        stages = reorder_stages(db, args.ids)
        counts = {row["name"]: row["count"] for row in get_stage_counts(db)}
        payload = [_stage_dict(stage, counts) for stage in stages]
    _print_json_or_table(
        args,
        payload,
        ["position", "id", "name", "applications"],
        [[item["position"], item["id"], item["name"], item["count"]] for item in payload],
    )
    return EXIT_OK


# --------------------------------------------------------------------------- #
# Companies
# --------------------------------------------------------------------------- #


def cmd_companies(args) -> int:
    from app.core.database import SessionLocal
    from app.services.company import get_companies

    with SessionLocal() as db:
        companies = get_companies(db, search=optional_text(args.search))
        payload = [
            {"id": company.id, "name": company.name, "website": company.website, "notes": company.notes}
            for company in companies
        ]
    _print_json_or_table(
        args,
        payload,
        ["id", "name", "website"],
        [[item["id"], item["name"], item["website"] or ""] for item in payload],
    )
    return EXIT_OK


def cmd_company_add(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.company import CompanyCreate
    from app.services.company import create_company

    with SessionLocal() as db:
        company = create_company(
            db,
            CompanyCreate(name=args.name.strip(), website=optional_text(args.website), notes=optional_text(args.notes)),
        )
        payload = {"id": company.id, "name": company.name, "website": company.website, "notes": company.notes}
    _print_json_or_table(args, payload, ["field", "value"], [[k, v or ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_company_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.company import CompanyUpdate
    from app.services.company import get_company, update_company

    updates = {}
    if args.name is not None:
        updates["name"] = args.name.strip()
    if args.website is not None:
        updates["website"] = optional_text(args.website)
    if args.notes is not None:
        updates["notes"] = optional_text(args.notes)
    if not updates:
        return fail("nothing to update", as_json=args.json, code=EXIT_USAGE)
    data = CompanyUpdate(**updates)
    with SessionLocal() as db:
        if get_company(db, args.id) is None:
            return fail(f"company {args.id} not found", as_json=args.json)
        company = update_company(db, args.id, data)
        payload = {"id": company.id, "name": company.name, "website": company.website, "notes": company.notes}
    _print_json_or_table(args, payload, ["field", "value"], [[k, v or ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_company_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.company import delete_company

    if not args.yes:
        return fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if not delete_company(db, args.id):
            return fail(f"company {args.id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"id": args.id, "deleted": True}))
    else:
        print(f"company {args.id} deleted")
    return EXIT_OK


# --------------------------------------------------------------------------- #
# Platforms
# --------------------------------------------------------------------------- #


def cmd_platform_add(args) -> int:
    from app.core import utcnow
    from app.core.database import SessionLocal
    from app.schemas.job_platform import JobPlatformCreate
    from app.services.job_platform import create_job_platform

    with SessionLocal() as db:
        platform = create_job_platform(
            db,
            JobPlatformCreate(
                name=args.name.strip(),
                icon=optional_text(args.icon),
                base_url=optional_text(args.base_url),
                applications_url=optional_text(args.applications_url),
                registered_at=utcnow(),
                manual_resume=bool(args.manual_resume),
            ),
        )
        payload = {
            "id": platform.id,
            "name": platform.name,
            "base_url": platform.base_url,
            "applications_url": platform.applications_url,
            "manual_resume": platform.manual_resume,
        }
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_platform_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.job_platform import JobPlatformUpdate
    from app.services.job_platform import get_job_platform, update_job_platform

    updates = {}
    if args.name is not None:
        updates["name"] = args.name.strip()
    if args.icon is not None:
        updates["icon"] = optional_text(args.icon)
    if args.base_url is not None:
        updates["base_url"] = optional_text(args.base_url)
    if args.applications_url is not None:
        updates["applications_url"] = optional_text(args.applications_url)
    if args.manual_resume is not None:
        updates["manual_resume"] = bool(args.manual_resume)
    if not updates:
        return fail("nothing to update", as_json=args.json, code=EXIT_USAGE)
    data = JobPlatformUpdate(**updates)
    with SessionLocal() as db:
        if get_job_platform(db, args.id) is None:
            return fail(f"platform {args.id} not found", as_json=args.json)
        platform = update_job_platform(db, args.id, data)
        payload = {
            "id": platform.id,
            "name": platform.name,
            "base_url": platform.base_url,
            "applications_url": platform.applications_url,
            "manual_resume": platform.manual_resume,
        }
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_platform_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.job_platform import delete_job_platform

    if not args.yes:
        return fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if not delete_job_platform(db, args.id):
            return fail(f"platform {args.id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"id": args.id, "deleted": True}))
    else:
        print(f"platform {args.id} deleted")
    return EXIT_OK


# --------------------------------------------------------------------------- #
# Appointments
# --------------------------------------------------------------------------- #


def _serialize_appointment(appointment) -> dict:
    return {
        "id": appointment.id,
        "application_id": appointment.application_id,
        "title": appointment.title,
        "type": appointment.type,
        "platform": appointment.platform,
        "meeting_url": appointment.meeting_url,
        "starts_at": appointment.starts_at.isoformat(),
        "ends_at": appointment.ends_at.isoformat() if appointment.ends_at else None,
        "notes": appointment.notes,
    }


def _show_appointment(args, item) -> None:
    if args.json:
        write_json(_serialize_appointment(item))
        return
    print_table(["field", "value"], [
        ["id", item.id],
        ["application_id", item.application_id],
        ["title", item.title],
        ["type", item.type],
        ["platform", item.platform],
        ["starts_at", item.starts_at.isoformat()],
        ["ends_at", item.ends_at.isoformat() if item.ends_at else None],
    ])


def _require_application(db, application_id: int | None) -> None:
    if application_id is None:
        return
    from app.services.application import get_application

    if get_application(db, application_id) is None:
        raise ValueError(f"application {application_id} not found")


def cmd_appointments(args) -> int:
    from app.core.database import SessionLocal
    from app.services.appointment import get_appointments

    start = parse_datetime(args.start)
    end = parse_datetime(args.end)
    with SessionLocal() as db:
        appointments = get_appointments(db, application_id=args.application_id, start=start, end=end)
        if args.json:
            write_json([_serialize_appointment(item) for item in appointments])
        else:
            print_table(
                ["id", "starts", "title", "type", "application"],
                [[item.id, item.starts_at.isoformat(), item.title, item.type, item.application_id]
                 for item in appointments],
            )
    return EXIT_OK


def cmd_appointment_add(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.appointment import AppointmentCreate
    from app.services.appointment import create_appointment

    starts_at = parse_datetime(args.starts_at)
    if starts_at is None:
        return fail("--starts-at is required", as_json=args.json, code=EXIT_USAGE)
    data = AppointmentCreate(
        application_id=args.application_id,
        title=args.title.strip(),
        type=args.type,
        platform=optional_text(args.platform),
        meeting_url=optional_text(args.meeting_url),
        starts_at=starts_at,
        ends_at=parse_datetime(args.ends_at),
        notes=optional_text(args.notes),
    )
    with SessionLocal() as db:
        _require_application(db, data.application_id)
        appointment = create_appointment(db, data)
        _show_appointment(args, appointment)
    return EXIT_OK


def cmd_appointment_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.appointment import AppointmentUpdate
    from app.services.appointment import get_appointment, update_appointment

    updates = {}
    if args.title is not None:
        updates["title"] = args.title.strip()
    if args.type is not None:
        updates["type"] = args.type
    if args.platform is not None:
        updates["platform"] = optional_text(args.platform)
    if args.meeting_url is not None:
        updates["meeting_url"] = optional_text(args.meeting_url)
    if args.starts_at is not None:
        updates["starts_at"] = parse_datetime(args.starts_at)
    if args.ends_at is not None:
        updates["ends_at"] = optional_text(args.ends_at) and parse_datetime(args.ends_at)
    if args.notes is not None:
        updates["notes"] = optional_text(args.notes)
    if args.application_id is not None or args.clear_application:
        updates["application_id"] = None if args.clear_application else args.application_id
    if not updates:
        return fail("nothing to update", as_json=args.json, code=EXIT_USAGE)
    data = AppointmentUpdate(**updates)
    with SessionLocal() as db:
        if get_appointment(db, args.id) is None:
            return fail(f"appointment {args.id} not found", as_json=args.json)
        _require_application(db, data.application_id)
        appointment = update_appointment(db, args.id, data)
        _show_appointment(args, appointment)
    return EXIT_OK


def cmd_appointment_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.appointment import delete_appointment

    if not args.yes:
        return fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if not delete_appointment(db, args.id):
            return fail(f"appointment {args.id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"id": args.id, "deleted": True}))
    else:
        print(f"appointment {args.id} deleted")
    return EXIT_OK


# --------------------------------------------------------------------------- #
# Resumes
# --------------------------------------------------------------------------- #


def _serialize_resume(resume) -> dict:
    return {
        "id": resume.id,
        "name": resume.name,
        "description": resume.description,
        "archived_at": resume.archived_at.isoformat() if resume.archived_at else None,
        "created_at": resume.created_at.isoformat(),
        "updated_at": resume.updated_at.isoformat(),
    }


def cmd_resumes(args) -> int:
    from app.core.database import SessionLocal
    from app.services.resume import get_resumes

    with SessionLocal() as db:
        resumes = get_resumes(db, archived=args.archived)
        payload = [_serialize_resume(resume) for resume in resumes]
    _print_json_or_table(
        args,
        payload,
        ["id", "name", "description", "archived"],
        [[item["id"], item["name"], item["description"] or "", item["archived_at"] or ""] for item in payload],
    )
    return EXIT_OK


def cmd_resume_add(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.resume import ResumeCreate
    from app.services.resume import upload_resume

    path = Path(args.file).expanduser().resolve()
    if not path.is_file():
        return fail(f"file not found: {path}", as_json=args.json)
    if path.stat().st_size > MAX_RESUME_BYTES:
        return fail("file exceeds 10 MB", as_json=args.json)
    # Read at most one byte past the limit instead of loading a huge file.
    with path.open("rb") as handle:
        data = handle.read(MAX_RESUME_BYTES + 1)
    if not data:
        return fail("file is empty", as_json=args.json)
    if len(data) > MAX_RESUME_BYTES:
        return fail("file exceeds 10 MB", as_json=args.json)
    ResumeCreate(name=args.name.strip(), description=optional_text(args.description))
    with SessionLocal() as db:
        resume = upload_resume(db, name=args.name.strip(), description=optional_text(args.description), data=data)
        payload = _serialize_resume(resume)
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_resume_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.resume import ResumeUpdate
    from app.services.resume import get_resume, update_resume

    updates = {}
    if args.name is not None:
        updates["name"] = args.name.strip()
    if args.description is not None:
        updates["description"] = optional_text(args.description)
    if not updates:
        return fail("nothing to update", as_json=args.json, code=EXIT_USAGE)
    data = ResumeUpdate(**updates)
    with SessionLocal() as db:
        if get_resume(db, args.id) is None:
            return fail(f"resume {args.id} not found", as_json=args.json)
        resume = update_resume(db, args.id, data)
        payload = _serialize_resume(resume)
    _print_json_or_table(args, payload, ["field", "value"], [[k, v if v is not None else ""] for k, v in payload.items()])
    return EXIT_OK


def cmd_resume_download(args) -> int:
    from app.core.database import SessionLocal
    from app.services.resume import get_resume_for_download

    with SessionLocal() as db:
        resume, source = get_resume_for_download(db, args.id)
        destination = Path(args.out).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(Path(source).read_bytes())
        payload = {"id": resume.id, "saved_to": str(destination)}
    if args.json:
        print(json.dumps(payload))
    else:
        print(f"resume {resume.id} saved to {destination}")
    return EXIT_OK


def cmd_resume_archive(args) -> int:
    from app.core.database import SessionLocal
    from app.services.resume import archive_resume

    with SessionLocal() as db:
        resume = archive_resume(db, args.id)
        if resume is None:
            return fail(f"resume {args.id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"id": args.id, "archived": True}))
    else:
        print(f"resume {args.id} archived")
    return EXIT_OK


def cmd_resume_restore(args) -> int:
    from app.core.database import SessionLocal
    from app.services.resume import restore_resume

    with SessionLocal() as db:
        resume = restore_resume(db, args.id)
        if resume is None:
            return fail(f"resume {args.id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"id": args.id, "archived": False}))
    else:
        print(f"resume {args.id} restored")
    return EXIT_OK


def cmd_resume_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.resume import delete_resume

    if not args.yes:
        return fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if not delete_resume(db, args.id):
            return fail(f"resume {args.id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"id": args.id, "deleted": True}))
    else:
        print(f"resume {args.id} deleted")
    return EXIT_OK


def register(sub, with_common) -> None:
    history = with_common(sub.add_parser("history", help="list an application's stage history"))
    history.add_argument("application_id", type=int)
    history.set_defaults(func=cmd_history)

    history_edit = with_common(sub.add_parser("history-edit", help="edit a stage history entry"))
    history_edit.add_argument("application_id", type=int)
    history_edit.add_argument("history_id", type=int)
    history_edit.add_argument("--stage")
    history_edit.add_argument("--date")
    history_edit.add_argument("--notes")
    history_edit.set_defaults(func=cmd_history_edit)

    history_rm = with_common(sub.add_parser("history-rm", help="delete a stage history entry"))
    history_rm.add_argument("application_id", type=int)
    history_rm.add_argument("history_id", type=int)
    history_rm.add_argument("--yes", action="store_true")
    history_rm.set_defaults(func=cmd_history_rm)

    stage_add = with_common(sub.add_parser("stage-add", help="add a pipeline stage"))
    stage_add.add_argument("--name", required=True)
    stage_add.set_defaults(func=cmd_stage_add)

    stage_edit = with_common(sub.add_parser("stage-edit", help="rename or reposition a pipeline stage"))
    stage_edit.add_argument("id", type=int)
    stage_edit.add_argument("--name")
    stage_edit.add_argument("--position", type=int)
    stage_edit.set_defaults(func=cmd_stage_edit)

    stage_rm = with_common(sub.add_parser("stage-rm", help="delete an unused pipeline stage"))
    stage_rm.add_argument("id", type=int)
    stage_rm.add_argument("--yes", action="store_true")
    stage_rm.set_defaults(func=cmd_stage_rm)

    stage_order = with_common(sub.add_parser("stage-order", help="reorder stages by id"))
    stage_order.add_argument("ids", type=int, nargs="+")
    stage_order.set_defaults(func=cmd_stage_order)

    companies = with_common(sub.add_parser("companies", help="list companies"))
    companies.add_argument("--search")
    companies.set_defaults(func=cmd_companies)

    company_add = with_common(sub.add_parser("company-add", help="create a company"))
    company_add.add_argument("--name", required=True)
    company_add.add_argument("--website")
    company_add.add_argument("--notes")
    company_add.set_defaults(func=cmd_company_add)

    company_edit = with_common(sub.add_parser("company-edit", help="edit a company"))
    company_edit.add_argument("id", type=int)
    company_edit.add_argument("--name")
    company_edit.add_argument("--website")
    company_edit.add_argument("--notes")
    company_edit.set_defaults(func=cmd_company_edit)

    company_rm = with_common(sub.add_parser("company-rm", help="delete a company"))
    company_rm.add_argument("id", type=int)
    company_rm.add_argument("--yes", action="store_true")
    company_rm.set_defaults(func=cmd_company_rm)

    platform_add = with_common(sub.add_parser("platform-add", help="create a platform"))
    platform_add.add_argument("--name", required=True)
    platform_add.add_argument("--icon")
    platform_add.add_argument("--base-url")
    platform_add.add_argument("--applications-url")
    platform_add.add_argument("--manual-resume", action="store_true")
    platform_add.set_defaults(func=cmd_platform_add)

    platform_edit = with_common(sub.add_parser("platform-edit", help="edit a platform"))
    platform_edit.add_argument("id", type=int)
    platform_edit.add_argument("--name")
    platform_edit.add_argument("--icon")
    platform_edit.add_argument("--base-url")
    platform_edit.add_argument("--applications-url")
    platform_edit.add_argument(
        "--manual-resume",
        dest="manual_resume",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="set or clear the manual-resume flag",
    )
    platform_edit.set_defaults(func=cmd_platform_edit)

    platform_rm = with_common(sub.add_parser("platform-rm", help="delete a platform"))
    platform_rm.add_argument("id", type=int)
    platform_rm.add_argument("--yes", action="store_true")
    platform_rm.set_defaults(func=cmd_platform_rm)

    appointments = with_common(sub.add_parser("appointments", help="list appointments"))
    appointments.add_argument("--application-id", type=int)
    appointments.add_argument("--start")
    appointments.add_argument("--end")
    appointments.set_defaults(func=cmd_appointments)

    appointment_add = with_common(sub.add_parser("appointment-add", help="schedule an appointment"))
    appointment_add.add_argument("--title", required=True)
    appointment_add.add_argument("--type", required=True, help="interview, assessment, project, meeting, other")
    appointment_add.add_argument("--starts-at", required=True)
    appointment_add.add_argument("--ends-at")
    appointment_add.add_argument("--application-id", type=int)
    appointment_add.add_argument("--platform")
    appointment_add.add_argument("--meeting-url")
    appointment_add.add_argument("--notes")
    appointment_add.set_defaults(func=cmd_appointment_add)

    appointment_edit = with_common(sub.add_parser("appointment-edit", help="edit an appointment"))
    appointment_edit.add_argument("id", type=int)
    appointment_edit.add_argument("--title")
    appointment_edit.add_argument("--type")
    appointment_edit.add_argument("--starts-at")
    appointment_edit.add_argument("--ends-at")
    appointment_edit.add_argument("--application-id", type=int)
    appointment_edit.add_argument("--clear-application", action="store_true")
    appointment_edit.add_argument("--platform")
    appointment_edit.add_argument("--meeting-url")
    appointment_edit.add_argument("--notes")
    appointment_edit.set_defaults(func=cmd_appointment_edit)

    appointment_rm = with_common(sub.add_parser("appointment-rm", help="delete an appointment"))
    appointment_rm.add_argument("id", type=int)
    appointment_rm.add_argument("--yes", action="store_true")
    appointment_rm.set_defaults(func=cmd_appointment_rm)

    resumes = with_common(sub.add_parser("resumes", help="list resumes"))
    resumes.add_argument("--archived", action="store_true")
    resumes.set_defaults(func=cmd_resumes)

    resume_add = with_common(sub.add_parser("resume-add", help="upload a resume file"))
    resume_add.add_argument("--name", required=True)
    resume_add.add_argument("--file", required=True)
    resume_add.add_argument("--description")
    resume_add.set_defaults(func=cmd_resume_add)

    resume_edit = with_common(sub.add_parser("resume-edit", help="rename or describe a resume"))
    resume_edit.add_argument("id", type=int)
    resume_edit.add_argument("--name")
    resume_edit.add_argument("--description")
    resume_edit.set_defaults(func=cmd_resume_edit)

    resume_download = with_common(sub.add_parser("resume-download", help="save a resume to a file"))
    resume_download.add_argument("id", type=int)
    resume_download.add_argument("--out", required=True)
    resume_download.set_defaults(func=cmd_resume_download)

    resume_archive = with_common(sub.add_parser("resume-archive", help="archive a resume"))
    resume_archive.add_argument("id", type=int)
    resume_archive.set_defaults(func=cmd_resume_archive)

    resume_restore = with_common(sub.add_parser("resume-restore", help="restore a resume"))
    resume_restore.add_argument("id", type=int)
    resume_restore.set_defaults(func=cmd_resume_restore)

    resume_rm = with_common(sub.add_parser("resume-rm", help="delete a resume and its file"))
    resume_rm.add_argument("id", type=int)
    resume_rm.add_argument("--yes", action="store_true")
    resume_rm.set_defaults(func=cmd_resume_rm)
