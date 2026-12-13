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
        except TimeoutError as error:
            raise ToolError("The request took too long. Try a shorter one.") from error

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
    status: Annotated[Optional[str], Field(description="saved, active, in_progress, closed, rejected or offered")] = None,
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
    status: Annotated[str, Field(description="saved, active, in_progress, closed, rejected or offered")] = "active",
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
    status: Annotated[Optional[str], Field(description="saved, active, in_progress, closed, rejected or offered")] = None,
    applied_on: Annotated[Optional[str], Field(description="Application date, YYYY-MM-DD")] = None,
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
        if applied_on is not None:
            updates["applied_at"] = date.fromisoformat(applied_on)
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
    from app.services.stage import get_stage_counts

    with _session() as db:
        return get_stage_counts(db, archived=archived)


@mcp.tool()
@_expected_errors
def create_stage(
    name: Annotated[str, Field(description="New stage name, e.g. 'technical interview'")],
) -> dict:
    """Add a custom pipeline stage at the end of the pipeline."""
    from app.services.stage import create_stage as create, get_stage_counts

    with _session() as db:
        stage = create(db, name)
        counts = {row["name"]: row["count"] for row in get_stage_counts(db)}
        return {"id": stage.id, "name": stage.name, "position": stage.position, "count": counts.get(stage.name, 0)}


@mcp.tool()
@_expected_errors
def update_stage(
    stage_id: Annotated[int, Field(description="Stage id", ge=1)],
    name: Annotated[Optional[str], Field(description="New name; history and applications are updated")] = None,
    position: Annotated[Optional[int], Field(description="New zero-based position", ge=0)] = None,
) -> dict:
    """Rename or reposition a stage. Renaming keeps all history entries."""
    from app.services.stage import get_stage_counts, update_stage as update

    if name is None and position is None:
        raise ValueError("nothing to update")
    with _session() as db:
        stage = update(db, stage_id, name=name, position=position)
        counts = {row["name"]: row["count"] for row in get_stage_counts(db)}
        return {"id": stage.id, "name": stage.name, "position": stage.position, "count": counts.get(stage.name, 0)}


@mcp.tool()
@_expected_errors
def reorder_stages(
    ids: Annotated[list[int], Field(description="Every stage id in the desired order")],
) -> list[dict]:
    """Reorder the pipeline. Pass every stage id exactly once."""
    from app.services.stage import get_stage_counts, reorder_stages as reorder

    with _session() as db:
        stages = reorder(db, ids)
        counts = {row["name"]: row["count"] for row in get_stage_counts(db)}
        return [
            {"id": stage.id, "name": stage.name, "position": stage.position, "count": counts.get(stage.name, 0)}
            for stage in stages
        ]


@mcp.tool()
@_expected_errors
def delete_stage(
    stage_id: Annotated[int, Field(description="Stage id", ge=1)],
    confirm: Annotated[bool, Field(description="Must be true")] = False,
) -> dict:
    """Delete an unused stage. Rename stages that still have history instead."""
    from app.services.stage import delete_stage as delete

    if not confirm:
        raise ValueError("pass confirm=true to delete")
    with _session() as db:
        if not delete(db, stage_id):
            raise ValueError(f"stage {stage_id} not found")
        return {"id": stage_id, "deleted": True}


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


@mcp.tool()
@_expected_errors
def list_companies(
    search: Annotated[Optional[str], Field(description="Filter by company name")] = None,
) -> list[dict]:
    """List companies in the directory."""
    from app.services.company import get_companies

    with _session() as db:
        return [
            {"id": row.id, "name": row.name, "website": row.website, "notes": row.notes}
            for row in get_companies(db, search=search)
        ]


@mcp.tool()
@_expected_errors
def create_company(
    name: Annotated[str, Field(description="Company name")],
    website: Annotated[Optional[str], Field(description="Company website")] = None,
    notes: Annotated[Optional[str], Field(description="Free-form notes")] = None,
) -> dict:
    """Create a company and link applications that already used the same name."""
    from app.schemas.company import CompanyCreate
    from app.services.company import create_company as create

    with _session() as db:
        company = create(db, CompanyCreate(name=name.strip(), website=website, notes=notes))
        return {"id": company.id, "name": company.name, "website": company.website, "notes": company.notes}


@mcp.tool()
@_expected_errors
def update_company(
    company_id: Annotated[int, Field(description="Company id", ge=1)],
    name: Annotated[Optional[str], Field(description="New name")] = None,
    website: Annotated[Optional[str], Field(description="New website")] = None,
    notes: Annotated[Optional[str], Field(description="New notes")] = None,
) -> dict:
    """Update a company. Renaming keeps linked applications in sync."""
    from app.schemas.company import CompanyUpdate
    from app.services.company import update_company as update

    updates = {}
    if name is not None:
        updates["name"] = name.strip()
    if website is not None:
        updates["website"] = website
    if notes is not None:
        updates["notes"] = notes
    if not updates:
        raise ValueError("nothing to update")
    with _session() as db:
        company = update(db, company_id, CompanyUpdate(**updates))
        if company is None:
            raise ValueError(f"company {company_id} not found")
        return {"id": company.id, "name": company.name, "website": company.website, "notes": company.notes}


@mcp.tool()
@_expected_errors
def delete_company(
    company_id: Annotated[int, Field(description="Company id", ge=1)],
    confirm: Annotated[bool, Field(description="Must be true")] = False,
) -> dict:
    """Delete a company. Its applications keep their free-text company name."""
    from app.services.company import delete_company as delete

    if not confirm:
        raise ValueError("pass confirm=true to delete")
    with _session() as db:
        if not delete(db, company_id):
            raise ValueError(f"company {company_id} not found")
        return {"id": company_id, "deleted": True}


@mcp.tool()
@_expected_errors
def create_platform(
    name: Annotated[str, Field(description="Platform name")],
    base_url: Annotated[Optional[str], Field(description="Platform base URL")] = None,
    applications_url: Annotated[Optional[str], Field(description="Applications page URL")] = None,
    icon: Annotated[Optional[str], Field(description="Icon URL")] = None,
    manual_resume: Annotated[bool, Field(description="Resume is filled manually on the platform")] = False,
) -> dict:
    """Create a job platform."""
    from app.core import utcnow
    from app.schemas.job_platform import JobPlatformCreate
    from app.services.job_platform import create_job_platform

    with _session() as db:
        platform = create_job_platform(
            db,
            JobPlatformCreate(
                name=name.strip(),
                icon=icon,
                base_url=base_url,
                applications_url=applications_url,
                registered_at=utcnow(),
                manual_resume=manual_resume,
            ),
        )
        return {
            "id": platform.id,
            "name": platform.name,
            "base_url": platform.base_url,
            "applications_url": platform.applications_url,
            "manual_resume": platform.manual_resume,
        }


@mcp.tool()
@_expected_errors
def update_platform(
    platform_id: Annotated[int, Field(description="Platform id", ge=1)],
    name: Annotated[Optional[str], Field(description="New name")] = None,
    base_url: Annotated[Optional[str], Field(description="New base URL")] = None,
    applications_url: Annotated[Optional[str], Field(description="New applications URL")] = None,
    icon: Annotated[Optional[str], Field(description="New icon URL")] = None,
    manual_resume: Annotated[Optional[bool], Field(description="Manual resume flag")] = None,
) -> dict:
    """Update a job platform."""
    from app.schemas.job_platform import JobPlatformUpdate
    from app.services.job_platform import update_job_platform

    updates = {}
    if name is not None:
        updates["name"] = name.strip()
    if base_url is not None:
        updates["base_url"] = base_url
    if applications_url is not None:
        updates["applications_url"] = applications_url
    if icon is not None:
        updates["icon"] = icon
    if manual_resume is not None:
        updates["manual_resume"] = manual_resume
    if not updates:
        raise ValueError("nothing to update")
    with _session() as db:
        platform = update_job_platform(db, platform_id, JobPlatformUpdate(**updates))
        if platform is None:
            raise ValueError(f"platform {platform_id} not found")
        return {
            "id": platform.id,
            "name": platform.name,
            "base_url": platform.base_url,
            "applications_url": platform.applications_url,
            "manual_resume": platform.manual_resume,
        }


@mcp.tool()
@_expected_errors
def delete_platform(
    platform_id: Annotated[int, Field(description="Platform id", ge=1)],
    confirm: Annotated[bool, Field(description="Must be true")] = False,
) -> dict:
    """Delete an unused platform. Platforms with applications cannot be deleted."""
    from app.services.job_platform import delete_job_platform

    if not confirm:
        raise ValueError("pass confirm=true to delete")
    with _session() as db:
        if not delete_job_platform(db, platform_id):
            raise ValueError(f"platform {platform_id} not found")
        return {"id": platform_id, "deleted": True}


def _appointment_dict(appointment) -> dict:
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


def _check_application(db, application_id: Optional[int]) -> None:
    if application_id is None:
        return
    from app.services.application import get_application

    if get_application(db, application_id) is None:
        raise ValueError(f"application {application_id} not found")


@mcp.tool()
@_expected_errors
def list_appointments(
    application_id: Annotated[Optional[int], Field(description="Only this application")] = None,
    start: Annotated[Optional[str], Field(description="From this ISO date/time")] = None,
    end: Annotated[Optional[str], Field(description="Up to this ISO date/time")] = None,
) -> list[dict]:
    """List interviews and other appointments in chronological order."""
    from app.services.appointment import get_appointments

    start_at = datetime.fromisoformat(start) if start else None
    end_at = datetime.fromisoformat(end) if end else None
    with _session() as db:
        return [
            _appointment_dict(row)
            for row in get_appointments(db, application_id=application_id, start=start_at, end=end_at)
        ]


@mcp.tool()
@_expected_errors
def create_appointment(
    title: Annotated[str, Field(description="Appointment title")],
    type: Annotated[str, Field(description="interview, assessment, project, meeting or other")],
    starts_at: Annotated[str, Field(description="Start date/time, ISO 8601")],
    application_id: Annotated[Optional[int], Field(description="Linked application")] = None,
    ends_at: Annotated[Optional[str], Field(description="End date/time, ISO 8601")] = None,
    platform: Annotated[Optional[str], Field(description="Where it happens")] = None,
    meeting_url: Annotated[Optional[str], Field(description="Meeting URL")] = None,
    notes: Annotated[Optional[str], Field(description="Notes")] = None,
) -> dict:
    """Schedule an interview or another appointment."""
    from app.schemas.appointment import AppointmentCreate
    from app.services.appointment import create_appointment as create

    data = AppointmentCreate(
        application_id=application_id,
        title=title.strip(),
        type=type,
        starts_at=datetime.fromisoformat(starts_at),
        ends_at=datetime.fromisoformat(ends_at) if ends_at else None,
        platform=platform,
        meeting_url=meeting_url,
        notes=notes,
    )
    with _session() as db:
        _check_application(db, data.application_id)
        return _appointment_dict(create(db, data))


@mcp.tool()
@_expected_errors
def update_appointment(
    appointment_id: Annotated[int, Field(description="Appointment id", ge=1)],
    title: Annotated[Optional[str], Field(description="New title")] = None,
    type: Annotated[Optional[str], Field(description="New type")] = None,
    starts_at: Annotated[Optional[str], Field(description="New start, ISO 8601")] = None,
    ends_at: Annotated[Optional[str], Field(description="New end, ISO 8601")] = None,
    application_id: Annotated[Optional[int], Field(description="New linked application")] = None,
    clear_application: Annotated[bool, Field(description="Remove the application link")] = False,
    platform: Annotated[Optional[str], Field(description="New platform")] = None,
    meeting_url: Annotated[Optional[str], Field(description="New meeting URL")] = None,
    notes: Annotated[Optional[str], Field(description="New notes")] = None,
) -> dict:
    """Update an appointment, including moving it to another application."""
    from app.schemas.appointment import AppointmentUpdate
    from app.services.appointment import update_appointment as update

    updates = {}
    if title is not None:
        updates["title"] = title.strip()
    if type is not None:
        updates["type"] = type
    if starts_at is not None:
        updates["starts_at"] = datetime.fromisoformat(starts_at)
    if ends_at is not None:
        updates["ends_at"] = datetime.fromisoformat(ends_at) if ends_at.strip() else None
    if platform is not None:
        updates["platform"] = platform
    if meeting_url is not None:
        updates["meeting_url"] = meeting_url
    if notes is not None:
        updates["notes"] = notes
    if clear_application:
        updates["application_id"] = None
    elif application_id is not None:
        updates["application_id"] = application_id
    if not updates:
        raise ValueError("nothing to update")
    with _session() as db:
        _check_application(db, updates.get("application_id"))
        appointment = update(db, appointment_id, AppointmentUpdate(**updates))
        if appointment is None:
            raise ValueError(f"appointment {appointment_id} not found")
        return _appointment_dict(appointment)


@mcp.tool()
@_expected_errors
def delete_appointment(
    appointment_id: Annotated[int, Field(description="Appointment id", ge=1)],
    confirm: Annotated[bool, Field(description="Must be true")] = False,
) -> dict:
    """Delete an appointment."""
    from app.services.appointment import delete_appointment as delete

    if not confirm:
        raise ValueError("pass confirm=true to delete")
    with _session() as db:
        if not delete(db, appointment_id):
            raise ValueError(f"appointment {appointment_id} not found")
        return {"id": appointment_id, "deleted": True}


def _resume_dict(resume) -> dict:
    return {
        "id": resume.id,
        "name": resume.name,
        "description": resume.description,
        "archived_at": resume.archived_at.isoformat() if resume.archived_at else None,
        "created_at": resume.created_at.isoformat(),
        "updated_at": resume.updated_at.isoformat(),
    }


@mcp.tool()
@_expected_errors
def list_resumes(
    archived: Annotated[bool, Field(description="List archived resumes")] = False,
) -> list[dict]:
    """List stored resumes (metadata only; file paths are never exposed)."""
    from app.services.resume import get_resumes

    with _session() as db:
        return [_resume_dict(resume) for resume in get_resumes(db, archived=archived)]


@mcp.tool()
@_expected_errors
def create_resume(
    name: Annotated[str, Field(description="Resume name")],
    content_base64: Annotated[str, Field(description="PDF file content, base64 encoded")],
    description: Annotated[Optional[str], Field(description="Optional description")] = None,
) -> dict:
    """Upload a resume from base64 content (max 10 MB)."""
    import base64

    from app.core.constants import MAX_RESUME_BASE64_CHARS, MAX_RESUME_BYTES
    from app.schemas.resume import ResumeCreate
    from app.services.resume import upload_resume

    if not name.strip():
        raise ValueError("name is required")
    # Reject before decoding: a huge base64 payload must not be materialized.
    if len(content_base64) > MAX_RESUME_BASE64_CHARS:
        raise ValueError("resume content exceeds 10 MB")
    try:
        data = base64.b64decode(content_base64, validate=True)
    except Exception as error:  # noqa: BLE001 - report a readable tool error
        raise ValueError(f"content_base64 is not valid base64: {error}") from error
    if not data:
        raise ValueError("resume content is empty")
    if len(data) > MAX_RESUME_BYTES:
        raise ValueError("resume content exceeds 10 MB")
    ResumeCreate(name=name.strip(), description=description)
    with _session() as db:
        return _resume_dict(upload_resume(db, name=name.strip(), description=description, data=data))


@mcp.tool()
@_expected_errors
def update_resume(
    resume_id: Annotated[int, Field(description="Resume id", ge=1)],
    name: Annotated[Optional[str], Field(description="New name")] = None,
    description: Annotated[Optional[str], Field(description="New description")] = None,
) -> dict:
    """Rename or describe a resume."""
    from app.schemas.resume import ResumeUpdate
    from app.services.resume import update_resume as update

    updates = {}
    if name is not None:
        updates["name"] = name.strip()
    if description is not None:
        updates["description"] = description
    if not updates:
        raise ValueError("nothing to update")
    with _session() as db:
        resume = update(db, resume_id, ResumeUpdate(**updates))
        if resume is None:
            raise ValueError(f"resume {resume_id} not found")
        return _resume_dict(resume)


@mcp.tool()
@_expected_errors
def archive_resume(
    resume_id: Annotated[int, Field(description="Resume id", ge=1)],
) -> dict:
    """Archive a resume without deleting its file."""
    from app.services.resume import archive_resume as archive

    with _session() as db:
        if archive(db, resume_id) is None:
            raise ValueError(f"resume {resume_id} not found")
        return {"id": resume_id, "archived": True}


@mcp.tool()
@_expected_errors
def restore_resume(
    resume_id: Annotated[int, Field(description="Resume id", ge=1)],
) -> dict:
    """Restore an archived resume."""
    from app.services.resume import restore_resume as restore

    with _session() as db:
        if restore(db, resume_id) is None:
            raise ValueError(f"resume {resume_id} not found")
        return {"id": resume_id, "archived": False}


@mcp.tool()
@_expected_errors
def delete_resume(
    resume_id: Annotated[int, Field(description="Resume id", ge=1)],
    confirm: Annotated[bool, Field(description="Must be true")] = False,
) -> dict:
    """Delete a resume and its stored file."""
    from app.services.resume import delete_resume as delete

    if not confirm:
        raise ValueError("pass confirm=true to delete")
    with _session() as db:
        if not delete(db, resume_id):
            raise ValueError(f"resume {resume_id} not found")
        return {"id": resume_id, "deleted": True}


def _history_dict(entry) -> dict:
    return {
        "id": entry.id,
        "application_id": entry.application_id,
        "stage": entry.stage,
        "date": entry.date.isoformat(),
        "notes": entry.notes,
    }


@mcp.tool()
@_expected_errors
def list_application_history(
    application_id: Annotated[int, Field(description="Application id", ge=1)],
) -> list[dict]:
    """List an application's stage history, oldest first."""
    from app.services.application_history import get_history

    with _session() as db:
        _require_application(db, application_id)
        return [_history_dict(entry) for entry in get_history(db, application_id)]


@mcp.tool()
@_expected_errors
def update_application_history(
    application_id: Annotated[int, Field(description="Application id", ge=1)],
    history_id: Annotated[int, Field(description="History entry id", ge=1)],
    stage: Annotated[Optional[str], Field(description="New stage")] = None,
    date: Annotated[Optional[str], Field(description="New date/time, ISO 8601")] = None,
    notes: Annotated[Optional[str], Field(description="New notes")] = None,
) -> dict:
    """Edit one stage history entry; the application stage follows the latest entry."""
    from app.schemas.application_history import ApplicationHistoryUpdate
    from app.services.application_history import update_history_entry

    updates = {}
    if stage is not None:
        updates["stage"] = stage
    if date is not None:
        updates["date"] = datetime.fromisoformat(date)
    if notes is not None:
        updates["notes"] = notes
    if not updates:
        raise ValueError("nothing to update")
    with _session() as db:
        entry = update_history_entry(db, application_id, history_id, ApplicationHistoryUpdate(**updates))
        return _history_dict(entry)


@mcp.tool()
@_expected_errors
def delete_application_history(
    application_id: Annotated[int, Field(description="Application id", ge=1)],
    history_id: Annotated[int, Field(description="History entry id", ge=1)],
    confirm: Annotated[bool, Field(description="Must be true")] = False,
) -> dict:
    """Delete one stage history entry (the last remaining entry cannot be removed)."""
    from app.services.application_history import delete_history_entry

    if not confirm:
        raise ValueError("pass confirm=true to delete")
    with _session() as db:
        delete_history_entry(db, application_id, history_id)
        return {"application_id": application_id, "history_id": history_id, "deleted": True}


# Actions, deadlines, reminders, checklists and contacts live in their own
# module; they are registered here so the stdio server exposes one tool set.
from app.mcp_actions import register as _register_action_tools  # noqa: E402
from app.mcp_data import register as _register_data_tools  # noqa: E402

_register_action_tools(mcp, _session, _expected_errors)
_register_data_tools(mcp, _session, _expected_errors)


from app import mcp_capture as _mcp_capture

_mcp_capture.register(mcp)


from app import mcp_career as _mcp_career

_mcp_career.register(mcp, _session, _expected_errors)


def _ensure_local_database() -> None:
    """Create and seed the SQLite database on first run.

    Hosts launch the server without a setup step, so a missing local database
    is initialized in place.
    """
    from sqlalchemy import inspect

    from app.core.config import settings
    from app.core.database import engine

    if inspect(engine).has_table("application"):
        from app.services.data_transfer import recover_pending_restore
        from app.services.resume import reconcile_pending_resume_deletions

        recover_pending_restore()
        reconcile_pending_resume_deletions()
        return

    from app.cli import _run_alembic_upgrade
    from app.core.database import SessionLocal
    from app.services.job_platform import seed_default_platforms

    _run_alembic_upgrade(settings.database_url)
    with SessionLocal() as db:
        seed_default_platforms(db)
    from app.services.resume import reconcile_pending_resume_deletions

    reconcile_pending_resume_deletions()
    print("jobappliestracker: initialized local SQLite database", file=sys.stderr)


def main() -> None:
    """Console entry point (``jat-mcp``). stdio is the default transport."""
    _ensure_local_database()
    mcp.run()


if __name__ == "__main__":
    # stdio is the default transport; protocol traffic uses stdout.
    main()
