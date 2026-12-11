import json
import logging
import os
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.storage import delete_file, get_file_path, save_file
from app.core import utcnow
from app.models.resume import Resume
from app.schemas.resume import ResumeCreate, ResumeUpdate

logger = logging.getLogger(__name__)
DELETION_DIR_NAME = ".resume-deletions"


def get_resume(db: Session, resume_id: int) -> Resume | None:
    return db.query(Resume).filter(Resume.id == resume_id).first()


def get_resumes(db: Session, archived: bool = False) -> list[Resume]:
    query = db.query(Resume)
    if archived:
        query = query.filter(Resume.archived_at.is_not(None))
    else:
        query = query.filter(Resume.archived_at.is_(None))
    return query.order_by(Resume.created_at.desc()).all()


def upload_resume(db: Session, name: str, description: str | None, data: bytes) -> Resume:
    stored_path = save_file(name, data)
    resume = Resume(name=name, description=description, file_path=stored_path)
    db.add(resume)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        delete_file(stored_path)
        raise HTTPException(status_code=409, detail="A resume with this name already exists")
    db.refresh(resume)
    return resume


def update_resume(db: Session, resume_id: int, data: ResumeUpdate) -> Resume | None:
    resume = get_resume(db, resume_id)
    if resume is None:
        return None
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(resume, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A resume with this name already exists")
    db.refresh(resume)
    return resume


def _deletion_dir() -> Path:
    return settings.storage_path / DELETION_DIR_NAME


def _write_journal(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(entry), encoding="utf-8")
    os.replace(temporary, path)


def _read_journal(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("resume deletion journal unreadable; left in place")
        return None
    if not isinstance(data, dict):
        logger.warning("resume deletion journal invalid; left in place")
        return None
    required = {"resume_id", "stored_path", "quarantine"}
    if not required <= set(data):
        logger.warning("resume deletion journal incomplete; left in place")
        return None
    return data


def _remove_journal(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except OSError:
        logger.warning("resume deletion journal could not be removed; left in place")
        return False


def _unlink(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except OSError:
        return False


def _restore_quarantined(entry: dict) -> bool:
    """Put a quarantined file back at its original path, or drop a duplicate."""
    quarantine = _deletion_dir() / str(entry["quarantine"])
    original = Path(get_file_path(str(entry["stored_path"])))
    if not quarantine.exists():
        return True
    if original.exists():
        return _unlink(quarantine)
    try:
        original.parent.mkdir(parents=True, exist_ok=True)
        os.replace(quarantine, original)
        return True
    except OSError:
        logger.warning(
            "resume %s: quarantined file could not be restored; left for the next attempt",
            entry["resume_id"],
        )
        return False


def reconcile_resume_deletions(db: Session) -> int:
    """Finish or undo pending resume deletions from a previous attempt.

    Idempotent: the database decides the outcome. A resume that still exists
    gets its file back; a resume already deleted gets its quarantine removed.
    Every unresolved cleanup is logged and retried on the next run.
    """
    directory = _deletion_dir()
    if not directory.is_dir():
        return 0

    resolved = 0
    for journal in sorted(directory.glob("*.json")):
        entry = _read_journal(journal)
        if entry is None:
            continue
        resume_exists = get_resume(db, int(entry["resume_id"])) is not None
        if resume_exists:
            if not _restore_quarantined(entry):
                continue
        else:
            quarantine = directory / str(entry["quarantine"])
            if quarantine.exists() and not _unlink(quarantine):
                logger.warning(
                    "resume %s: quarantined file cleanup failed; left for the next attempt",
                    entry["resume_id"],
                )
                continue
        if _remove_journal(journal):
            resolved += 1
    return resolved


def reconcile_pending_resume_deletions() -> int:
    """Startup helper: touch the database only when a journal exists."""
    directory = _deletion_dir()
    if not directory.is_dir() or not any(directory.glob("*.json")):
        return 0
    from app.core.database import SessionLocal

    with SessionLocal() as db:
        return reconcile_resume_deletions(db)


def delete_resume(db: Session, resume_id: int) -> bool:
    """Delete a resume and its file without losing the record on file errors.

    The file is journaled and moved aside first; the database row is deleted
    only after that. A failed commit restores the file, and any leftover state
    is reconciled on the next startup or deletion attempt.
    """
    reconcile_resume_deletions(db)

    resume = get_resume(db, resume_id)
    if resume is None:
        return False

    file_path = Path(get_file_path(resume.file_path))
    journal: Path | None = None
    entry: dict | None = None
    if file_path.exists():
        directory = _deletion_dir()
        token = uuid4().hex
        entry = {
            "resume_id": resume.id,
            "stored_path": resume.file_path,
            "quarantine": f"{token}.bin",
        }
        journal = directory / f"{token}.json"
        try:
            _write_journal(journal, entry)
            original_path = file_path
            os.replace(original_path, directory / entry["quarantine"])
        except OSError as error:
            if journal is not None:
                _remove_journal(journal)
            raise HTTPException(
                status_code=409,
                detail="Resume file is in use and could not be deleted; the record was kept",
            ) from error

    try:
        db.delete(resume)
        db.commit()
    except Exception:
        db.rollback()
        if entry is not None and journal is not None:
            if _restore_quarantined(entry):
                _remove_journal(journal)
        raise

    if entry is not None and journal is not None:
        quarantine = _deletion_dir() / entry["quarantine"]
        if quarantine.exists() and not _unlink(quarantine):
            logger.warning(
                "resume %s: deletion committed but quarantined file cleanup failed; left for the next attempt",
                resume_id,
            )
        else:
            _remove_journal(journal)
    return True


def archive_resume(db: Session, resume_id: int) -> Resume | None:
    resume = get_resume(db, resume_id)
    if resume is None:
        return None
    resume.archived_at = utcnow()
    db.commit()
    db.refresh(resume)
    return resume


def restore_resume(db: Session, resume_id: int) -> Resume | None:
    resume = get_resume(db, resume_id)
    if resume is None:
        return None
    resume.archived_at = None
    db.commit()
    db.refresh(resume)
    return resume


def get_resume_for_download(db: Session, resume_id: int) -> tuple[Resume, str]:
    resume = get_resume(db, resume_id)
    if resume is None:
        raise HTTPException(status_code=404, detail="Resume not found")
    if resume.archived_at is not None:
        raise HTTPException(status_code=404, detail="Resume is archived")
    resolved_path = get_file_path(resume.file_path)
    if not os.path.exists(resolved_path):
        raise HTTPException(status_code=404, detail="Resume file not found on disk")
    return resume, resolved_path
