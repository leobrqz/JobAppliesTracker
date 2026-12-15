"""Command line interface for JobAppliesTracker.

Run it as ``jat`` after ``pip install -e .`` or as ``python -m app.cli`` from
the ``backend`` directory. It talks to the same SQLite database as the API and
reuses the backend service rules, so validation, salary coherence, company
linking and stage history behave exactly like the web UI.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app import cli_actions, cli_assistant, cli_capture, cli_career, cli_resources
from app.cli_support import (
    EXIT_OK,
    EXIT_USAGE,
    fail,
    optional_text,
    parse_date,
    parse_datetime,
    print_table,
    write_json,
)

_fail = fail
_print_table = print_table
_parse_date = parse_date
_parse_datetime = parse_datetime
_optional_text = optional_text

BACKEND_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _normalize_db_argument(value: str) -> str:
    """Turn a file path or sqlite URL into a SQLite URL."""
    raw = value.strip()
    if raw.startswith("sqlite:///"):
        raw = raw[len("sqlite:///"):]
    elif "://" in raw:
        raise ValueError("the CLI only supports SQLite databases")
    if raw == ":memory:":
        return "sqlite:///:memory:"
    return f"sqlite:///{Path(raw).expanduser().resolve().as_posix()}"


def _parse_salary(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value.replace(",", "").strip())
    except InvalidOperation:
        raise ValueError("invalid salary") from None


def _short(value: object, limit: int = 40) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _run_alembic_upgrade(db_url: str) -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.attributes["db_url"] = db_url
    command.upgrade(config, "head")


def _seed(db) -> list[str]:
    from app.services.job_platform import seed_default_platforms

    created = seed_default_platforms(db)
    return [platform.name for platform in created]


def _print_application(db, app, *, as_json: bool, include_history: bool = False) -> None:
    from app.services.application import serialize_application

    payload = serialize_application(app)
    if include_history:
        from app.services.application_history import get_history

        payload["history"] = [
            {
                "id": entry.id,
                "stage": entry.stage,
                "date": entry.date.isoformat(),
                "notes": entry.notes,
            }
            for entry in get_history(db, app.id)
        ]
    if as_json:
        write_json(payload)
        return
    fields = ("id", "job_title", "company", "work_mode", "contract_type", "seniority",
              "status", "stage", "applied_at", "platform", "platform_id", "company_id",
              "resume_id", "archived_at", "created_at", "updated_at")
    rows = [[key, payload[key]] for key in fields]
    _print_table(["field", "value"], rows)
    if include_history:
        print("\nHistory:")
        _print_table(
            ["date", "stage"],
            [[item["date"], item["stage"]] for item in payload["history"]],
        )


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #


def cmd_init(args) -> int:
    from app.core.config import settings
    from app.core.database import SessionLocal

    _run_alembic_upgrade(settings.database_url)
    from app.services.resume import reconcile_pending_resume_deletions

    reconcile_pending_resume_deletions()
    if settings.sqlite_path is not None:
        print(f"database: {settings.sqlite_path}")
    else:
        print("database initialized")
    if args.seed:
        with SessionLocal() as db:
            created = _seed(db)
        print(f"seeded platforms: {', '.join(created) if created else 'none (already present)'}")
    print("ready")
    return EXIT_OK


def cmd_add(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.application import ApplicationCreate
    from app.services.application import create_application
    from app.services.company import resolve_company
    from app.services.job_platform import resolve_platform

    applied = _parse_date(args.applied) or date.today()
    company_name = _optional_text(args.company)

    # Validate the whole application before opening a session or creating a
    # platform/company, so a rejected command has no partial side effects.
    draft = ApplicationCreate(
        platform_id=0,
        job_title=args.role.strip(),
        company=company_name,
        salary=_parse_salary(args.salary),
        salary_currency=_optional_text(args.currency),
        pay_period=_optional_text(args.period),
        seniority=_optional_text(args.seniority),
        contract_type=_optional_text(args.regime),
        work_mode=args.mode,
        application_url=_optional_text(args.url),
        current_stage=args.stage,
        status=args.status,
        applied_at=applied,
    )

    with SessionLocal() as db:
        platform = resolve_platform(db, args.platform)
        company = resolve_company(db, company_name)
        data = draft.model_copy(
            update={
                "platform_id": platform.id,
                "company_id": company.id if company else None,
            }
        )
        application = create_application(db, data)
        _print_application(db, application, as_json=args.json)
    return EXIT_OK


def cmd_list(args) -> int:
    from app.core.constants import normalize_work_mode
    from app.core.database import SessionLocal
    from app.services.application import get_applications, serialize_application
    from app.services.job_platform import resolve_platform

    with SessionLocal() as db:
        platform_id = None
        if args.platform:
            platform_id = resolve_platform(db, args.platform, create=False).id
        applications = get_applications(
            db,
            status=_optional_text(args.status),
            stage=_optional_text(args.stage),
            platform_id=platform_id,
            archived=args.archived,
            work_mode=normalize_work_mode(args.mode),
            q=args.q,
            limit=args.limit,
        )
        payload = [serialize_application(application) for application in applications]

    if args.json:
        write_json(payload)
        return EXIT_OK
    _print_table(
        ["id", "company", "role", "mode", "regime", "stage", "status", "applied", "platform"],
        [
            [
                item["id"],
                _short(item["company"], 28),
                _short(item["job_title"], 36),
                item["work_mode"] or "",
                item["contract_type"] or "",
                item["stage"],
                item["status"],
                item["applied_at"] or "",
                item["platform"] or "",
            ]
            for item in payload
        ],
    )
    print(f"\n{len(payload)} application(s)")
    return EXIT_OK


def cmd_show(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application import get_application

    with SessionLocal() as db:
        application = get_application(db, args.id)
        if application is None:
            return _fail(f"application {args.id} not found", as_json=args.json)
        _print_application(db, application, as_json=args.json, include_history=True)
    return EXIT_OK


def cmd_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.application import ApplicationUpdate
    from app.services.application import get_application, update_application
    from app.services.company import resolve_company
    from app.services.job_platform import resolve_platform

    with SessionLocal() as db:
        application = get_application(db, args.id)
        if application is None:
            return _fail(f"application {args.id} not found", as_json=args.json)

        updates: dict = {}
        if args.role is not None:
            updates["job_title"] = args.role.strip()
        if args.company is not None:
            updates["company"] = _optional_text(args.company)
        if args.mode is not None:
            updates["work_mode"] = args.mode
        if args.regime is not None:
            updates["contract_type"] = _optional_text(args.regime)
        if args.seniority is not None:
            updates["seniority"] = _optional_text(args.seniority)
        if args.status is not None:
            updates["status"] = args.status
        if args.url is not None:
            updates["application_url"] = _optional_text(args.url)
        if args.applied is not None:
            updates["applied_at"] = _parse_date(args.applied)
        if args.clear_salary:
            updates["salary"] = None
            updates["salary_currency"] = None
            updates["pay_period"] = None
        elif args.salary is not None:
            salary = _parse_salary(args.salary)
            updates["salary"] = salary
            if salary is not None:
                updates["salary_currency"] = _optional_text(args.currency) or application.salary_currency
                updates["pay_period"] = _optional_text(args.period) or application.pay_period
            else:
                updates["salary_currency"] = None
                updates["pay_period"] = None
        elif args.currency is not None or args.period is not None:
            if application.salary is None:
                return _fail("set a salary before currency or pay period", as_json=args.json)
            updates["salary_currency"] = _optional_text(args.currency) or application.salary_currency
            updates["pay_period"] = _optional_text(args.period) or application.pay_period

        if not updates and args.platform is None:
            return _fail("nothing to update", as_json=args.json, code=EXIT_USAGE)

        # Validate before resolving names, so an invalid field cannot leave a
        # newly created company or platform behind.
        if updates:
            ApplicationUpdate(**updates)

        if args.company is not None:
            company = resolve_company(db, updates["company"])
            updates["company_id"] = company.id if company else None
        if args.platform is not None:
            updates["platform_id"] = resolve_platform(db, args.platform).id

        data = ApplicationUpdate(**updates)
        updated = update_application(db, args.id, data)
        _print_application(db, updated, as_json=args.json)
    return EXIT_OK


def cmd_move(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.application_history import ApplicationHistoryCreate
    from app.services.application import get_application
    from app.services.application_history import advance_stage

    with SessionLocal() as db:
        application = get_application(db, args.id)
        if application is None:
            return _fail(f"application {args.id} not found", as_json=args.json)
        when = _parse_datetime(args.date, fallback=datetime.now())
        entry = advance_stage(
            db,
            args.id,
            ApplicationHistoryCreate(stage=args.stage, date=when, notes=_optional_text(args.note)),
        )
        payload = {
            "application_id": args.id,
            "stage": entry.stage,
            "date": entry.date.isoformat(),
            "notes": entry.notes,
        }
        db.refresh(application)
        payload["current_stage"] = application.current_stage
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(f"application {args.id} moved to '{payload['stage']}'")
    return EXIT_OK


def cmd_stages(args) -> int:
    from app.core.database import SessionLocal
    from app.services.stage import get_stage_counts, list_stages

    with SessionLocal() as db:
        counts = {row["name"]: row["count"] for row in get_stage_counts(db, archived=args.archived)}
        stages = list_stages(db)
        payload = [
            {
                "id": stage.id,
                "name": stage.name,
                "position": stage.position,
                "count": counts.get(stage.name, 0),
            }
            for stage in stages
        ]
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
        return EXIT_OK
    _print_table(
        ["position", "id", "stage", "applications"],
        [[row["position"], row["id"], row["name"], row["count"]] for row in payload],
    )
    return EXIT_OK


def cmd_platforms(args) -> int:
    from app.core.database import SessionLocal
    from app.services.job_platform import get_job_platforms

    with SessionLocal() as db:
        platforms = get_job_platforms(db)
        payload = [
            {
                "id": platform.id,
                "name": platform.name,
                "base_url": platform.base_url,
                "applications_url": platform.applications_url,
                "manual_resume": platform.manual_resume,
            }
            for platform in platforms
        ]
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
        return EXIT_OK
    _print_table(
        ["id", "name", "manual resume", "base url"],
        [[item["id"], item["name"], "yes" if item["manual_resume"] else "no", item["base_url"] or ""] for item in payload],
    )
    return EXIT_OK


def cmd_stats(args) -> int:
    from app.core.database import SessionLocal
    from app.services.meta import get_stats

    with SessionLocal() as db:
        stats = get_stats(db)
    if args.json:
        print(json.dumps(stats, ensure_ascii=False))
        return EXIT_OK
    print(f"active: {stats['active']}   archived: {stats['archived']}   offers: {stats['offers']}")
    _print_table(
        ["stage", "count"],
        [[row["name"], row["count"]] for row in stats["by_stage"] if row["count"]],
    )
    return EXIT_OK


def cmd_archive(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application import archive_application

    with SessionLocal() as db:
        application = archive_application(db, args.id)
        if application is None:
            return _fail(f"application {args.id} not found", as_json=args.json)
        if args.json:
            print(json.dumps({"id": args.id, "archived": True}, ensure_ascii=False))
        else:
            print(f"application {args.id} archived")
    return EXIT_OK


def cmd_restore(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application import restore_application

    with SessionLocal() as db:
        application = restore_application(db, args.id)
        if application is None:
            return _fail(f"application {args.id} not found", as_json=args.json)
        if args.json:
            print(json.dumps({"id": args.id, "archived": False}, ensure_ascii=False))
        else:
            print(f"application {args.id} restored")
    return EXIT_OK


def cmd_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application import delete_application, get_application

    if not args.yes:
        return _fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        application = get_application(db, args.id)
        if application is None:
            return _fail(f"application {args.id} not found", as_json=args.json)
        delete_application(db, args.id)
    if args.json:
        print(json.dumps({"id": args.id, "deleted": True}, ensure_ascii=False))
    else:
        print(f"application {args.id} deleted")
    return EXIT_OK


def cmd_export(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application import get_applications, serialize_application
    from app.services.data_transfer import _csv_safe

    columns = [
        "id",
        "company",
        "job_title",
        "work_mode",
        "contract_type",
        "seniority",
        "status",
        "stage",
        "applied_at",
        "application_url",
        "platform",
        "salary",
        "salary_currency",
        "pay_period",
    ]
    with SessionLocal() as db:
        applications = get_applications(db, archived=args.archived)
        rows = [serialize_application(application) for application in applications]

    if args.out == "-":
        handle = sys.stdout
        close = False
    else:
        destination = Path(args.out).expanduser()
        destination.parent.mkdir(parents=True, exist_ok=True)
        handle = destination.open("w", encoding="utf-8", newline="")
        close = True
    try:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _csv_safe(value) for key, value in row.items()})
    finally:
        if close:
            handle.close()
    if args.out != "-" and not args.json:
        print(f"exported {len(rows)} application(s) to {args.out}")
    return EXIT_OK


def cmd_backup(args) -> int:
    from app.core.database import SessionLocal
    from app.services.data_transfer import build_backup_zip_locked

    destination = Path(args.out).expanduser() if args.out else Path(
        f"jobappliestracker-backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
    )
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        manifest = build_backup_zip_locked(db, destination)
    payload = {
        "backup": str(destination),
        "storage_files": manifest["storage_files"],
        "counts": manifest["counts"],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(f"backup written to {destination}")
        print(f"attachments: {payload['storage_files']}")
        print(f"counts: {json.dumps(payload['counts'], ensure_ascii=False)}")
    return EXIT_OK


def cmd_restore_backup(args) -> int:
    from starlette.datastructures import UploadFile

    from app.core.database import SessionLocal
    from app.services.data_transfer import MAX_UPLOAD_BYTES, restore_backup

    if not args.yes:
        return _fail("refusing to restore without --yes", as_json=args.json, code=EXIT_USAGE)
    source = Path(args.input).expanduser().resolve()
    if not source.is_file():
        return _fail(f"backup file not found: {source}", as_json=args.json)
    if source.stat().st_size > MAX_UPLOAD_BYTES:
        return _fail("backup file is too large", as_json=args.json)
    with source.open("rb") as handle:
        upload = UploadFile(file=handle, filename=source.name)
        with SessionLocal() as db:
            result = restore_backup(db, upload)
    from app.core.database import engine

    engine.dispose()
    payload = {
        "restored": True,
        "counts": result["counts"],
        "integrity": result["integrity"],
        "safety_backup": result["safety_backup"],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print("restore complete")
        print(f"counts: {json.dumps(payload['counts'], ensure_ascii=False)}")
        print(f"safety backup: {payload['safety_backup']}")
    return EXIT_OK


def cmd_db_backup(args) -> int:
    from app.core.config import settings

    source = settings.sqlite_path
    if source is None:
        return _fail("backup is only available for SQLite databases", as_json=args.json)
    if not source.exists():
        return _fail(f"database not found at {source}", as_json=args.json)
    destination = Path(args.out).expanduser() if args.out else source.with_name(
        f"{source.stem}-backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}{source.suffix}"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    # The SQLite backup API reads through the WAL; a plain file copy can miss
    # committed rows that are still only in the -wal file.
    with sqlite3.connect(source) as source_connection, sqlite3.connect(destination) as target_connection:
        source_connection.backup(target_connection)
    if args.json:
        print(json.dumps({"backup": str(destination)}, ensure_ascii=False))
    else:
        print(f"backup written to {destination}")
    return EXIT_OK


# --------------------------------------------------------------------------- #
# Parser
# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jat",
        description="Track job applications from the terminal (same rules as the web app).",
    )
    parser.add_argument(
        "--db",
        help="SQLite file or database URL (default: DATABASE_URL or ./jobappliestracker.db)",
    )
    parser.add_argument("--json", action="store_true", help="export full JSON, which may include private fields")
    sub = parser.add_subparsers(dest="command")

    def with_common(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        # Same destinations as the root flags, defaulting to SUPPRESS so the
        # root value is kept when the flag is not repeated after the command.
        p.add_argument("--db", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
        p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
        return p

    init = with_common(sub.add_parser("init", help="create/upgrade the database and seed default platforms"))
    init.add_argument("--no-seed", dest="seed", action="store_false", help="skip default platforms")
    init.set_defaults(func=cmd_init, seed=True)

    add = with_common(sub.add_parser("add", help="add an application"))
    add.add_argument("--role", "-r", required=True, help="job title")
    add.add_argument("--company", "-c")
    add.add_argument("--mode", help="remote | hybrid | onsite (also remoto/hibrido/presencial)")
    add.add_argument("--regime", help="contract type, e.g. CLT, PJ, internship")
    add.add_argument("--status", default="active")
    add.add_argument("--stage", default="application")
    add.add_argument("--applied", help="application date (YYYY-MM-DD, default today)")
    add.add_argument("--platform", help="platform name or id (default: Direct)")
    add.add_argument("--url", help="job posting URL")
    add.add_argument("--salary")
    add.add_argument("--currency", help="3-letter currency code, e.g. BRL")
    add.add_argument("--period", help="annual | monthly | hourly")
    add.add_argument("--seniority")
    add.set_defaults(func=cmd_add)

    listing = with_common(sub.add_parser("list", help="list applications"))
    listing.add_argument("--q", help="search company, role, platform, stage or status")
    listing.add_argument("--status")
    listing.add_argument("--stage")
    listing.add_argument("--mode", help="remote | hybrid | onsite")
    listing.add_argument("--platform", help="platform name or id")
    listing.add_argument("--archived", action="store_true")
    listing.add_argument("--limit", type=int)
    listing.set_defaults(func=cmd_list)

    show = with_common(sub.add_parser("show", help="show one application and its stage history"))
    show.add_argument("id", type=int)
    show.set_defaults(func=cmd_show)

    edit = with_common(sub.add_parser("edit", help="edit an application"))
    edit.add_argument("id", type=int)
    edit.add_argument("--role", "-r")
    edit.add_argument("--company", "-c")
    edit.add_argument("--mode")
    edit.add_argument("--regime")
    edit.add_argument("--status")
    edit.add_argument("--seniority")
    edit.add_argument("--url")
    edit.add_argument("--applied")
    edit.add_argument("--platform")
    edit.add_argument("--salary")
    edit.add_argument("--clear-salary", action="store_true", help="remove salary and its currency/period")
    edit.add_argument("--currency")
    edit.add_argument("--period")
    edit.set_defaults(func=cmd_edit)

    move = with_common(sub.add_parser("move", help="move an application to a stage"))
    move.add_argument("id", type=int)
    move.add_argument("stage")
    move.add_argument("--note")
    move.add_argument("--date", help="when the stage changed (default now)")
    move.set_defaults(func=cmd_move)

    stages = with_common(sub.add_parser("stages", help="list stages with application counts"))
    stages.add_argument("--archived", action="store_true")
    stages.set_defaults(func=cmd_stages)

    sub_platforms = with_common(
        sub.add_parser("platforms", help="list platforms available for applications")
    )
    sub_platforms.set_defaults(func=cmd_platforms)

    stats = with_common(sub.add_parser("stats", help="summary counts"))
    stats.set_defaults(func=cmd_stats)

    archive = with_common(sub.add_parser("archive", help="archive an application"))
    archive.add_argument("id", type=int)
    archive.set_defaults(func=cmd_archive)

    restore = with_common(sub.add_parser("restore", help="restore an archived application"))
    restore.add_argument("id", type=int)
    restore.set_defaults(func=cmd_restore)

    rm = with_common(sub.add_parser("rm", help="delete an application"))
    rm.add_argument("id", type=int)
    rm.add_argument("--yes", action="store_true", help="confirm deletion")
    rm.set_defaults(func=cmd_rm)

    export = with_common(sub.add_parser("export", help="export applications to CSV"))
    export.add_argument("--out", default="-", help="output file (default: stdout)")
    export.add_argument("--archived", action="store_true")
    export.set_defaults(func=cmd_export)

    backup = with_common(
        sub.add_parser("backup", help="create a full ZIP backup (database and attachments)")
    )
    backup.add_argument("--out", help="destination ZIP (default: timestamped file in the current directory)")
    backup.set_defaults(func=cmd_backup)

    restore_backup = with_common(
        sub.add_parser("restore-backup", help="restore a full ZIP backup, replacing local data")
    )
    restore_backup.add_argument("--in", dest="input", required=True, help="backup ZIP to restore")
    restore_backup.add_argument("--yes", action="store_true", help="confirm the data replacement")
    restore_backup.set_defaults(func=cmd_restore_backup)

    db = with_common(sub.add_parser("db", help="database maintenance"))
    db_sub = db.add_subparsers(dest="db_command")

    backup = with_common(db_sub.add_parser("backup", help="copy the SQLite database file"))
    backup.add_argument("--out", help="destination file")
    backup.set_defaults(func=cmd_db_backup)

    cli_resources.register(sub, with_common)
    cli_actions.register(sub, with_common)
    cli_capture.register(sub, with_common)
    cli_assistant.register(sub, with_common)
    cli_career.register(sub, with_common)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not getattr(args, "command", None):
        parser.print_help()
        return EXIT_USAGE
    if args.db:
        try:
            os.environ["DATABASE_URL"] = _normalize_db_argument(args.db)
        except ValueError as error:
            return _fail(str(error), as_json=getattr(args, "json", False), code=EXIT_USAGE)

    try:
        # A restore interrupted before the API restarted must not leave the
        # attachments in quarantine when the CLI is the first process to run.
        from app.services.data_transfer import recover_pending_restore

        recover_pending_restore()
        return int(args.func(args) or EXIT_OK)
    except ValueError as error:
        return _fail(str(error), as_json=args.json)
    except Exception as error:  # noqa: BLE001 - CLI boundary: report, do not traceback
        from fastapi import HTTPException
        from pydantic import ValidationError

        if isinstance(error, HTTPException):
            return _fail(str(error.detail), as_json=args.json)
        if isinstance(error, ValidationError):
            messages = "; ".join(
                f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
                for item in error.errors()
            )
            return _fail(messages, as_json=args.json)
        return _fail(str(error), as_json=args.json)


if __name__ == "__main__":
    sys.exit(main())
