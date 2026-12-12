"""CLI commands for URL capture and application documents."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from app.cli_support import EXIT_ERROR, EXIT_OK, EXIT_USAGE, fail, optional_text, parse_date, print_table


def _print_document(document, *, as_json: bool) -> None:
    payload = {
        "id": document.id,
        "application_id": document.application_id,
        "name": document.name,
        "document_type": document.document_type,
        "file_name": document.file_name,
        "content_type": document.content_type,
        "size_bytes": document.size_bytes,
        "description": document.description,
        "created_at": document.created_at.isoformat() if document.created_at else None,
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False))
        return
    print_table(["field", "value"], [[key, value] for key, value in payload.items()])


def cmd_capture(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.application import ApplicationCreate
    from app.services.application import create_application, serialize_application
    from app.services.company import resolve_company
    from app.services.job_capture import (
        FetchedPage,
        find_duplicates,
        match_platform,
        normalize_job_url,
        parse_job_page,
        fetch_job_page,
    )
    from app.services.job_platform import resolve_platform

    raw_url = args.url or args.url_flag
    if not raw_url:
        return fail("a job URL is required", as_json=args.json, code=EXIT_USAGE)
    url = normalize_job_url(raw_url)
    try:
        if args.html_file:
            html = Path(args.html_file).expanduser().read_text(encoding="utf-8")
            page = FetchedPage(url=url, html=html)
        else:
            page = fetch_job_page(url)
    except OSError as error:
        return fail(f"could not read --html-file: {error}", as_json=args.json)

    parsed = parse_job_page(page.html)
    fields = parsed.fields
    description = parsed.description
    if args.description_file:
        try:
            description = Path(args.description_file).expanduser().read_text(encoding="utf-8").strip() or None
        except OSError as error:
            return fail(f"could not read --description-file: {error}", as_json=args.json)

    with SessionLocal() as db:
        platform = match_platform(db, page.url)
        duplicates = find_duplicates(
            db,
            url=page.url,
            company=args.company or fields.get("company"),
            job_title=args.role or fields.get("job_title"),
            exclude_application_id=args.exclude_application_id,
        )
        preview = {
            "url": page.url,
            "source": parsed.source,
            "fields": {
                **{key: value for key, value in fields.items() if key not in {"salary"}},
                "salary": str(fields["salary"]) if fields.get("salary") is not None else None,
                "platform_id": platform.id if platform else None,
                "platform_name": platform.name if platform else None,
                "status": args.status,
                "current_stage": args.stage,
            },
            "description": description,
            "warnings": parsed.warnings,
            "duplicates": [item.model_dump() for item in duplicates],
        }

        if not args.save:
            if args.json:
                print(json.dumps(preview, ensure_ascii=False, default=str))
            else:
                print_table(
                    ["field", "value"],
                    [
                        ["title", preview["fields"].get("job_title")],
                        ["company", preview["fields"].get("company")],
                        ["work mode", preview["fields"].get("work_mode")],
                        ["contract", preview["fields"].get("contract_type")],
                        ["seniority", preview["fields"].get("seniority")],
                        ["salary", preview["fields"].get("salary")],
                        ["platform", preview["fields"].get("platform_name")],
                        ["source", preview["source"]],
                        ["description", f"{len(description or '')} characters"],
                    ],
                )
                for warning in parsed.warnings:
                    print(f"warning: {warning}")
                for item in duplicates:
                    print(
                        f"duplicate: #{item.application_id} {item.job_title} "
                        f"({item.match_type}{', archived' if item.archived else ''})"
                    )
            return EXIT_OK

        if duplicates and not args.force_duplicate:
            ids = ", ".join(str(item.application_id) for item in duplicates)
            return fail(
                f"possible duplicate application(s): {ids}; use --force-duplicate to save anyway",
                as_json=args.json,
            )

        applied = parse_date(args.applied) or date.today()
        company_name = optional_text(args.company) or fields.get("company")
        job_title = (optional_text(args.role) or fields.get("job_title") or "").strip()
        if not job_title:
            return fail("could not detect the job title; use --role", as_json=args.json)
        draft = ApplicationCreate(
            platform_id=0,
            job_title=job_title,
            company=company_name,
            salary=fields.get("salary"),
            salary_currency=fields.get("salary_currency"),
            pay_period=fields.get("pay_period"),
            seniority=optional_text(args.seniority) or fields.get("seniority"),
            contract_type=optional_text(args.regime) or fields.get("contract_type"),
            work_mode=args.mode or fields.get("work_mode"),
            application_url=page.url,
            job_description=description,
            current_stage=args.stage,
            status=args.status,
            applied_at=applied,
        )
        platform = resolve_platform(db, args.platform or (platform.name if platform else None))
        company = resolve_company(db, company_name)
        data = draft.model_copy(
            update={
                "platform_id": platform.id,
                "company_id": company.id if company else None,
            }
        )
        application = create_application(db, data)
        payload = serialize_application(application)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, default=str))
    else:
        print(f"captured application {payload['id']}: {payload['job_title']} at {payload['company'] or '—'}")
    return EXIT_OK


def cmd_documents(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application_document import get_documents

    with SessionLocal() as db:
        documents = get_documents(db, args.application_id)
        rows = [
            [
                document.id,
                document.name,
                document.document_type,
                document.size_bytes,
                document.file_name or "",
            ]
            for document in documents
        ]
    if args.json:
        print(
            json.dumps(
                [
                    {
                        "id": document.id,
                        "application_id": document.application_id,
                        "name": document.name,
                        "document_type": document.document_type,
                        "file_name": document.file_name,
                        "content_type": document.content_type,
                        "size_bytes": document.size_bytes,
                        "description": document.description,
                    }
                    for document in documents
                ],
                ensure_ascii=False,
            )
        )
        return EXIT_OK
    print_table(["id", "name", "type", "bytes", "file"], rows)
    print(f"\n{len(rows)} document(s)")
    return EXIT_OK


def cmd_document_add(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application_document import upload_document

    try:
        data = Path(args.file).expanduser().read_bytes()
    except OSError as error:
        return fail(f"could not read --file: {error}", as_json=args.json)
    with SessionLocal() as db:
        document = upload_document(
            db,
            application_id=args.application_id,
            name=args.name,
            document_type=args.type,
            data=data,
            file_name=Path(args.file).name,
            content_type=None,
            description=args.description,
        )
        _print_document(document, as_json=args.json)
    return EXIT_OK


def _safe_download_name(document) -> str:
    """A document name is untrusted metadata; never let it choose a path."""
    raw = (document.file_name or document.name or "").replace("\\", "/")
    candidate = raw.rsplit("/", 1)[-1].strip().lstrip(".")
    candidate = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", candidate)[:120].strip(" .")
    return candidate or f"document-{document.id}"


def cmd_document_edit(args) -> int:
    from app.core.database import SessionLocal
    from app.schemas.application_document import ApplicationDocumentUpdate
    from app.services.application_document import get_document, update_document

    updates = {}
    if args.name is not None:
        updates["name"] = args.name.strip()
    if args.type is not None:
        updates["document_type"] = args.type
    if args.description is not None:
        updates["description"] = optional_text(args.description)
    if not updates:
        return fail("nothing to update", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if get_document(db, args.id) is None:
            return fail(f"document {args.id} not found", as_json=args.json)
        document = update_document(db, args.id, ApplicationDocumentUpdate(**updates))
        _print_document(document, as_json=args.json)
    return EXIT_OK


def cmd_document_download(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application_document import get_document_for_download

    destination = Path(args.out).expanduser() if args.out else None
    with SessionLocal() as db:
        document, resolved_path = get_document_for_download(db, args.id)
        target = destination or Path(_safe_download_name(document))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(Path(resolved_path).read_bytes())
    if args.json:
        print(json.dumps({"id": args.id, "path": str(target)}, ensure_ascii=False))
    else:
        print(f"document {args.id} written to {target}")
    return EXIT_OK


def cmd_document_rm(args) -> int:
    from app.core.database import SessionLocal
    from app.services.application_document import delete_document

    if not args.yes:
        return fail("refusing to delete without --yes", as_json=args.json, code=EXIT_USAGE)
    with SessionLocal() as db:
        if not delete_document(db, args.id):
            return fail(f"document {args.id} not found", as_json=args.json)
    if args.json:
        print(json.dumps({"id": args.id, "deleted": True}, ensure_ascii=False))
    else:
        print(f"document {args.id} deleted")
    return EXIT_OK


def register(sub, with_common) -> None:
    capture = with_common(
        sub.add_parser("capture", help="analyze a job URL and optionally save the application")
    )
    capture.add_argument("url", nargs="?", help="job posting URL")
    capture.add_argument("--url", dest="url_flag", help=argparse_url_help())
    capture.add_argument("--html-file", help="parse a saved HTML file instead of fetching the URL")
    capture.add_argument("--save", action="store_true", help="create the application from the captured data")
    capture.add_argument("--force-duplicate", action="store_true", help="save even when a duplicate is found")
    capture.add_argument("--role", "-r")
    capture.add_argument("--company", "-c")
    capture.add_argument("--mode")
    capture.add_argument("--regime")
    capture.add_argument("--seniority")
    capture.add_argument("--status", default="saved")
    capture.add_argument("--stage", default="application")
    capture.add_argument("--applied")
    capture.add_argument("--platform", help="platform name or id (default: detected or Direct)")
    capture.add_argument("--description-file", help="replace the copied description with a local text file")
    capture.add_argument("--exclude-application-id", type=int, help="ignore this id in duplicate checks")
    capture.set_defaults(func=cmd_capture)

    documents = with_common(sub.add_parser("documents", help="list documents attached to an application"))
    documents.add_argument("application_id", type=int)
    documents.set_defaults(func=cmd_documents)

    add = with_common(sub.add_parser("document-add", help="attach a file to an application"))
    add.add_argument("application_id", type=int)
    add.add_argument("--file", required=True)
    add.add_argument("--name")
    add.add_argument("--type", default="other", choices=["resume", "cover_letter", "portfolio", "other"])
    add.add_argument("--description")
    add.set_defaults(func=cmd_document_add)

    edit = with_common(sub.add_parser("document-edit", help="rename or reclassify a document"))
    edit.add_argument("id", type=int)
    edit.add_argument("--name")
    edit.add_argument("--type", choices=["resume", "cover_letter", "portfolio", "other"])
    edit.add_argument("--description")
    edit.set_defaults(func=cmd_document_edit)

    download = with_common(sub.add_parser("document-download", help="download a document to a local file"))
    download.add_argument("id", type=int)
    download.add_argument("--out")
    download.set_defaults(func=cmd_document_download)

    remove = with_common(sub.add_parser("document-rm", help="delete an application document"))
    remove.add_argument("id", type=int)
    remove.add_argument("--yes", action="store_true", help="confirm deletion")
    remove.set_defaults(func=cmd_document_rm)


def argparse_url_help() -> str:
    return "job posting URL (alternative to the positional URL)"
