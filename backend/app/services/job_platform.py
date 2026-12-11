from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import utcnow
from app.core.constants import DEFAULT_PLATFORM
from app.models.job_platform import JobPlatform
from app.models.platform_template import PlatformTemplate
from app.schemas.job_platform import JobPlatformCreate, JobPlatformUpdate
from fastapi import HTTPException


def get_job_platform(db: Session, platform_id: int) -> JobPlatform | None:
    return db.query(JobPlatform).filter(JobPlatform.id == platform_id).first()


def find_platform_by_name(db: Session, name: str) -> JobPlatform | None:
    return (
        db.query(JobPlatform)
        .filter(JobPlatform.name.ilike(name.strip()))
        .order_by(JobPlatform.id)
        .first()
    )


def resolve_platform(db: Session, value: str | int | None, *, create: bool = True) -> JobPlatform:
    """Find a platform by id or name, creating it when needed.

    The CLI and the MCP server accept a platform name so a local setup needs no
    manual id lookup; when nothing is given the ``Direct`` platform is used.
    """
    if isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit()):
        platform = get_job_platform(db, int(value))
        if platform is None:
            raise HTTPException(status_code=404, detail=f"Platform {value} not found")
        return platform

    name = (value or DEFAULT_PLATFORM).strip() or DEFAULT_PLATFORM
    platform = find_platform_by_name(db, name)
    if platform is not None:
        return platform
    if not create:
        raise HTTPException(status_code=404, detail=f"Platform '{name}' not found")

    # Flush only: the caller commits once, together with the application it is
    # creating or updating, so a later validation error leaves nothing behind.
    platform = JobPlatform(name=name, registered_at=utcnow(), manual_resume=False)
    db.add(platform)
    db.flush()
    return platform


def seed_default_platforms(db: Session) -> list[JobPlatform]:
    """Create the built-in platforms once, based on the seeded templates.

    Idempotent: platforms that already exist (by name) are left untouched, so
    running it again never duplicates or overwrites user data.
    """
    templates = db.query(PlatformTemplate).order_by(PlatformTemplate.id).all()
    wanted: list[dict] = [
        {
            "name": template.name,
            "icon": template.icon,
            "base_url": template.base_url,
            "applications_url": template.applications_url,
        }
        for template in templates
    ]
    wanted.append({"name": DEFAULT_PLATFORM, "icon": None, "base_url": None, "applications_url": None})

    created: list[JobPlatform] = []
    for item in wanted:
        if find_platform_by_name(db, item["name"]) is not None:
            continue
        platform = JobPlatform(
            name=item["name"],
            icon=item["icon"],
            base_url=item["base_url"],
            applications_url=item["applications_url"],
            registered_at=utcnow(),
            manual_resume=False,
        )
        db.add(platform)
        created.append(platform)
    if created:
        db.commit()
        for platform in created:
            db.refresh(platform)
    return created


def get_job_platforms(db: Session) -> list[JobPlatform]:
    return db.query(JobPlatform).order_by(JobPlatform.name).all()


def create_job_platform(db: Session, data: JobPlatformCreate) -> JobPlatform:
    platform = JobPlatform(
        name=data.name,
        icon=data.icon,
        base_url=data.base_url,
        applications_url=data.applications_url,
        registered_at=data.registered_at,
        manual_resume=data.manual_resume,
    )
    db.add(platform)
    db.commit()
    db.refresh(platform)
    return platform


def update_job_platform(db: Session, platform_id: int, data: JobPlatformUpdate) -> JobPlatform | None:
    platform = get_job_platform(db, platform_id)
    if platform is None:
        return None
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(platform, field, value)
    db.commit()
    db.refresh(platform)
    return platform


def delete_job_platform(db: Session, platform_id: int) -> bool:
    platform = get_job_platform(db, platform_id)
    if platform is None:
        return False
    try:
        db.delete(platform)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Platform has existing applications and cannot be deleted")
    return True
