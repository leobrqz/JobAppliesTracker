"""MCP stdio server exposing JobAppliesTracker operations to AI hosts.

Start it with ``python -m app.mcp_server`` (or ``jat-mcp``) from the
``backend`` directory. It uses the same SQLite database, the same Pydantic
schemas and the same services as the API, so validation and stage history
rules are identical in the web UI, the CLI and here.

Only protocol messages go to stdout: logging and errors stay on stderr.
"""

from __future__ import annotations

import functools
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.mcpserver import MCPServer
from pydantic import Field

mcp = MCPServer(
    "jobappliestracker",
    version="0.3.0",
    instructions=(
        "Track job applications stored in a local SQLite database. "
        "Search and read with search_applications/get_application, change data with "
        "create_application/update_application/move_application, and inspect the "
        "pipeline with list_stages/application_stats."
    ),
)


def _expected_errors(func):
    """Turn expected failures into ToolError so the model reads a useful message."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        from fastapi import HTTPException
        from mcp.server.mcpserver.exceptions import ToolError
        from pydantic import ValidationError

        try:
            return func(*args, **kwargs)
        except ToolError:
            raise
        except HTTPException as error:
            raise ToolError(str(error.detail)) from error
        except ValidationError as error:
            messages = "; ".join(
                f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
                for item in error.errors()
            )
            raise ToolError(messages) from error
        except ValueError as error:
            raise ToolError(str(error)) from error

    return wrapper


def _session():
    from app.core.database import SessionLocal

    return SessionLocal()


def _serialize(application) -> dict:
    from app.services.application import serialize_application

    return serialize_application(application)


def _require_application(db, application_id: int):
    from app.services.application import get_application

    application = get_application(db, application_id)
    if application is None:
        raise ValueError(f"application {application_id} not found")
    return application


@mcp.tool()
@_expected_errors
def search_applications(
    query: Annotated[Optional[str], Field(description="Free text: company, role, platform, stage or status")] = None,
    status: Annotated[Optional[str], Field(description="active, in_progress, closed, rejected or offered")] = None,
    stage: Annotated[Optional[str], Field(description="Pipeline stage, e.g. interview")] = None,
    work_mode: Annotated[Optional[str], Field(description="remote, hybrid or onsite")] = None,
    platform: Annotated[Optional[str], Field(description="Platform name or id")] = None,
    archived: Annotated[bool, Field(description="Search archived applications instead of active ones")] = False,
    limit: Annotated[int, Field(description="Maximum rows to return", ge=1, le=200)] = 50,
) -> list[dict]:
    """Search applications, newest first. Accent-insensitive text search."""
    from app.core.constants import normalize_work_mode
    from app.services.application import get_applications
    from app.services.job_platform import resolve_platform

    with _session() as db:
        platform_id = resolve_platform(db, platform, create=False).id if platform else None
        applications = get_applications(
            db,
            status=status,
            stage=stage,
            platform_id=platform_id,
            archived=archived,
            work_mode=normalize_work_mode(work_mode),
            q=query,
            limit=limit,
        )
        return [_serialize(application) for application in applications]


@mcp.tool()
@_expected_errors
def get_application(
    application_id: Annotated[int, Field(description="Application id", ge=1)],
) -> dict:
    """Read one application, including its stage history."""
    from app.services.application_history import get_history

    with _session() as db:
        application = _require_application(db, application_id)
        payload = _serialize(application)
        payload["history"] = [
            {
                "id": entry.id,
                "stage": entry.stage,
                "date": entry.date.isoformat(),
                "notes": entry.notes,
            }
            for entry in get_history(db, application_id)
        ]
        return payload


@mcp.tool()
@_expected_errors
def create_application(
    role: Annotated[str, Field(description="Job title")],
    company: Annotated[Optional[str], Field(description="Company name")] = None,
    work_mode: Annotated[Optional[str], Field(description="remote, hybrid or onsite")] = None,
    contract_type: Annotated[Optional[str], Field(description="Regime, e.g. CLT, PJ, internship")] = None,
    status: Annotated[str, Field(description="active, in_progress, closed, rejected or offered")] = "active",
    stage: Annotated[str, Field(description="Initial pipeline stage")] = "application",
    applied_on: Annotated[Optional[str], Field(description="Application date, YYYY-MM-DD")] = None,
    application_url: Annotated[Optional[str], Field(description="Job posting URL")] = None,
    platform: Annotated[Optional[str], Field(description="Platform name or id (default Direct)")] = None,
    salary: Annotated[Optional[float], Field(description="Salary amount", ge=0)] = None,
    salary_currency: Annotated[Optional[str], Field(description="ISO 4217 code, e.g. BRL")] = None,
    pay_period: Annotated[Optional[str], Field(description="annual, monthly or hourly")] = None,
    seniority: Annotated[Optional[str], Field(description="e.g. junior, mid, senior")] = None,
) -> dict:
    """Create an application. Salary needs currency and pay period, as in the UI."""
    from app.schemas.application import ApplicationCreate
    from app.services.application import create_application as create
    from app.services.company import resolve_company
    from app.services.job_platform import resolve_platform

    applied = date.fromisoformat(applied_on) if applied_on else date.today()
    # Validate every field before resolving/creating a platform or company, so a
    # rejected application leaves no rows behind.
    draft = ApplicationCreate(
        platform_id=0,
        job_title=role,
        company=company,
        work_mode=work_mode,
        contract_type=contract_type,
        status=status,
        current_stage=stage,
        applied_at=applied,
        application_url=application_url,
        salary=salary,
        salary_currency=salary_currency,
        pay_period=pay_period,
        seniority=seniority,
    )
    with _session() as db:
        platform_row = resolve_platform(db, platform)
        company_row = resolve_company(db, company)
        data = draft.model_copy(
            update={
                "platform_id": platform_row.id,
                "company_id": company_row.id if company_row else None,
            }
        )
        return _serialize(create(db, data))


@mcp.tool()
@_expected_errors
def update_application(
    application_id: Annotated[int, Field(description="Application id", ge=1)],
    role: Annotated[Optional[str], Field(description="New job title")] = None,
    company: Annotated[Optional[str], Field(description="New company name")] = None,
    work_mode: Annotated[Optional[str], Field(description="remote, hybrid or onsite")] = None,
    contract_type: Annotated[Optional[str], Field(description="Regime, e.g. CLT, PJ")] = None,
    status: Annotated[Optional[str], Field(description="active, in_progress, closed, rejected or offered")] = None,
    seniority: Annotated[Optional[str], Field(description="Seniority level")] = None,
    application_url: Annotated[Optional[str], Field(description="Job posting URL")] = None,
    platform: Annotated[Optional[str], Field(description="Platform name or id")] = None,
    salary: Annotated[Optional[float], Field(description="Salary amount", ge=0)] = None,
    salary_currency: Annotated[Optional[str], Field(description="ISO 4217 code")] = None,
    pay_period: Annotated[Optional[str], Field(description="annual, monthly or hourly")] = None,
    clear_salary: Annotated[bool, Field(description="Remove salary, currency and pay period")] = False,
) -> dict:
    """Update fields of an application. Stage changes go through move_application."""
    from app.schemas.application import ApplicationUpdate
    from app.services.application import update_application as update
    from app.services.company import resolve_company
    from app.services.job_platform import resolve_platform

    with _session() as db:
        application = _require_application(db, application_id)
        updates: dict = {}
        if company is not None:
            updates["company"] = company
        for key, value in {
            "job_title": role,
            "work_mode": work_mode,
            "contract_type": contract_type,
            "status": status,
            "seniority": seniority,
            "application_url": application_url,
        }.items():
            if value is not None:
                updates[key] = value
        if clear_salary:
            updates["salary"] = None
            updates["salary_currency"] = None
            updates["pay_period"] = None
        elif salary is not None:
            updates["salary"] = salary
            updates["salary_currency"] = salary_currency or application.salary_currency
            updates["pay_period"] = pay_period or application.pay_period
        elif salary_currency is not None or pay_period is not None:
            if application.salary is None:
                raise ValueError("set a salary before changing its currency or pay period")
            updates["salary_currency"] = salary_currency or application.salary_currency
            updates["pay_period"] = pay_period or application.pay_period
        if not updates and platform is None:
            raise ValueError("nothing to update")
        # Validate before creating any platform/company row.
        ApplicationUpdate(**updates)
        if company is not None:
            company_row = resolve_company(db, company)
            updates["company_id"] = company_row.id if company_row else None
        if platform is not None:
            updates["platform_id"] = resolve_platform(db, platform).id
        return _serialize(update(db, application_id, ApplicationUpdate(**updates)))


@mcp.tool()
@_expected_errors
def move_application(
    application_id: Annotated[int, Field(description="Application id", ge=1)],
    stage: Annotated[str, Field(description="New pipeline stage, e.g. interview")],
    note: Annotated[Optional[str], Field(description="Optional note for the history entry")] = None,
    occurred_at: Annotated[Optional[str], Field(description="When the change happened, ISO 8601")] = None,
) -> dict:
    """Move an application to a stage and append it to the stage history."""
    from app.schemas.application_history import ApplicationHistoryCreate
    from app.services.application_history import advance_stage

    with _session() as db:
        _require_application(db, application_id)
        when = datetime.fromisoformat(occurred_at) if occurred_at else datetime.now()
        entry = advance_stage(
            db,
            application_id,
            ApplicationHistoryCreate(stage=stage, date=when, notes=note),
        )
        return {
            "application_id": application_id,
            "stage": entry.stage,
            "date": entry.date.isoformat(),
            "notes": entry.notes,
        }


@mcp.tool()
@_expected_errors
def list_platforms() -> list[dict]:
    """List platforms available for applications (name and id)."""
    from app.services.job_platform import get_job_platforms

    with _session() as db:
        return [
            {
                "id": platform.id,
                "name": platform.name,
                "base_url": platform.base_url,
                "applications_url": platform.applications_url,
                "manual_resume": platform.manual_resume,
            }
            for platform in get_job_platforms(db)
        ]


@mcp.tool()
@_expected_errors
def list_stages(
    archived: Annotated[bool, Field(description="Count archived applications instead")] = False,
) -> list[dict]:
    """List pipeline stages with how many applications are in each."""
    from app.services.meta import get_stage_counts

    with _session() as db:
        return get_stage_counts(db, archived=archived)


@mcp.tool()
@_expected_errors
def application_stats() -> dict:
    """Totals by stage, status and work mode for the active pipeline."""
    from app.services.meta import get_stats

    with _session() as db:
        return get_stats(db)


@mcp.tool()
@_expected_errors
def archive_application(
    application_id: Annotated[int, Field(description="Application id", ge=1)],
) -> dict:
    """Archive an application without deleting its data."""
    from app.services.application import archive_application as archive

    with _session() as db:
        application = archive(db, application_id)
        if application is None:
            raise ValueError(f"application {application_id} not found")
        return {"id": application_id, "archived": True}


@mcp.tool()
@_expected_errors
def restore_application(
    application_id: Annotated[int, Field(description="Application id", ge=1)],
) -> dict:
    """Restore a previously archived application."""
    from app.services.application import restore_application as restore

    with _session() as db:
        application = restore(db, application_id)
        if application is None:
            raise ValueError(f"application {application_id} not found")
        return {"id": application_id, "archived": False}


@mcp.tool()
@_expected_errors
def delete_application(
    application_id: Annotated[int, Field(description="Application id", ge=1)],
    confirm: Annotated[bool, Field(description="Must be true; deletion is permanent")] = False,
) -> dict:
    """Permanently delete an application and its history. Requires confirm=true."""
    from app.services.application import delete_application as delete

    if not confirm:
        raise ValueError("pass confirm=true to delete permanently")
    with _session() as db:
        if not delete(db, application_id):
            raise ValueError(f"application {application_id} not found")
        return {"id": application_id, "deleted": True}


def _ensure_local_database() -> None:
    """Create and seed the SQLite database on first run.

    Hosts launch the server without a setup step, so a missing local database
    is initialized in place.
    """
    from sqlalchemy import inspect

    from app.core.config import settings
    from app.core.database import engine

    if inspect(engine).has_table("application"):
        return

    from app.cli import _run_alembic_upgrade
    from app.core.database import SessionLocal
    from app.services.job_platform import seed_default_platforms

    _run_alembic_upgrade(settings.database_url)
    with SessionLocal() as db:
        seed_default_platforms(db)
    print("jobappliestracker: initialized local SQLite database", file=sys.stderr)


def main() -> None:
    """Console entry point (``jat-mcp``). stdio is the default transport."""
    _ensure_local_database()
    mcp.run()


if __name__ == "__main__":
    # stdio is the default transport; protocol traffic uses stdout.
    main()
