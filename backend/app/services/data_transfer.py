"""Backup, restore and CSV export for a local JobAppliesTracker install.

The database and the uploaded attachments (``STORAGE_DIR``) are the only
state the app keeps, so a backup is a single ZIP with a consistent SQLite
snapshot plus ``storage/``. Restoring validates the whole archive on a
disposable copy first, keeps an automatic pre-restore backup, and rolls the
storage swap back if the database cannot be replaced. Nothing here trusts the
archive: member names, symlinks, sizes, the manifest and the SQLite file are
all checked before any live data is touched.
"""

from __future__ import annotations

import csv
import gc
import hashlib
import hmac
import io
import json
import logging
import os
import shutil
import sqlite3
import stat
import tempfile
import zipfile
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterable
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core import utcnow
from app.core.config import BACKEND_DIR, settings
from app.services.application import get_applications, serialize_application

logger = logging.getLogger(__name__)

BACKUP_FORMAT = "jobappliestracker-backup"
BACKUP_VERSION = 1
BACKUP_DB_NAME = "jobappliestracker.db"
MANIFEST_NAME = "manifest.json"
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
MAX_MEMBERS = 5000
MAX_SAFETY_BACKUPS = 5

# These live under STORAGE_DIR but are app bookkeeping, not attachments.
RESERVED_STORAGE_DIRS = (".restore-backups",)
REQUIRED_TABLES = {"application", "application_history", "job_platform", "resume"}

CSV_COLUMNS = [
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


# --------------------------------------------------------------------------- #
# Paths and helpers
# --------------------------------------------------------------------------- #


def database_path(db: Session) -> Path:
    """Resolve the SQLite file behind the request's session.

    Using the session keeps tests and alternate databases correct: checking
    ``settings`` here would make every request touch the default database.
    """
    bind = db.get_bind()
    if bind.dialect.name != "sqlite":
        raise HTTPException(status_code=400, detail="Only SQLite databases are supported")
    database = bind.url.database
    if not database or database == ":memory:":
        raise HTTPException(status_code=400, detail="This database has no file to back up")
    path = Path(database).expanduser().resolve()
    if not path.exists():
        raise HTTPException(status_code=400, detail="Database file not found")
    return path


def _storage_root() -> Path:
    root = settings.storage_path
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safety_dir() -> Path:
    directory = _storage_root() / ".restore-backups"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _snapshot_database(source: Path, destination: Path) -> None:
    """Copy a live SQLite file through the backup API (WAL-safe)."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with closing(sqlite3.connect(source, timeout=30)) as source_connection:
            with closing(sqlite3.connect(destination)) as target_connection:
                source_connection.backup(target_connection)
    except sqlite3.Error as error:
        raise HTTPException(status_code=409, detail=f"Could not read the database: {error}") from error


def _database_counts(path: Path) -> dict[str, int]:
    with closing(sqlite3.connect(path)) as connection:
        applications = connection.execute("SELECT COUNT(*) FROM application").fetchone()[0]
        resumes = connection.execute("SELECT COUNT(*) FROM resume").fetchone()[0]
        history = connection.execute("SELECT COUNT(*) FROM application_history").fetchone()[0]
        documents = connection.execute("SELECT COUNT(*) FROM application_document").fetchone()[0]
        actions = connection.execute("SELECT COUNT(*) FROM action").fetchone()[0]
        contacts = connection.execute("SELECT COUNT(*) FROM contact").fetchone()[0]
        checklist = connection.execute("SELECT COUNT(*) FROM action_checklist_item").fetchone()[0]
    return {
        "applications": int(applications),
        "resumes": int(resumes),
        "history_entries": int(history),
        "documents": int(documents),
        "actions": int(actions),
        "contacts": int(contacts),
        "checklist_items": int(checklist),
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _public_manifest(manifest: dict) -> dict:
    """Manifest safe to return to API/CLI/MCP clients (no attachment paths)."""
    return {key: value for key, value in manifest.items() if key != "files"}


def _referenced_attachments(db: Session) -> set[str]:
    """Archive names referenced by resume and document rows."""
    from app.models.application_document import ApplicationDocument
    from app.models.resume import Resume

    names: set[str] = set()
    paths = [row.file_path for row in db.query(Resume.file_path).all()]
    paths.extend(row.file_path for row in db.query(ApplicationDocument.file_path).all())
    for value in paths:
        try:
            parts = _safe_member(str(value))
        except HTTPException as error:
            raise HTTPException(
                status_code=409,
                detail="A stored attachment path is unsafe; back up after fixing the database",
            ) from error
        if not parts or parts[0] in RESERVED_STORAGE_DIRS:
            raise HTTPException(
                status_code=409,
                detail="A stored attachment uses a reserved path; back up after fixing the database",
            )
        names.add("storage/" + "/".join(parts))
    return names


def _storage_entries(storage: Path) -> Iterable[tuple[Path, str]]:
    """Yield (path, archive name) for attachment files worth backing up."""
    for path in sorted(storage.rglob("*")):
        try:
            relative = path.relative_to(storage)
        except ValueError:  # pragma: no cover - defensive
            continue
        if relative.parts and relative.parts[0] in RESERVED_STORAGE_DIRS:
            continue
        if relative.name == ".lock" and relative.parts and relative.parts[0] == ".resume-deletions":
            continue
        if path.is_symlink() or not path.is_file():
            continue
        yield path, "storage/" + relative.as_posix()


def _integrity_ok(path: Path) -> bool:
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as connection:
            row = connection.execute("PRAGMA integrity_check").fetchone()
            return bool(row and row[0] == "ok")
    except sqlite3.Error:
        return False


def _table_names(path: Path) -> set[str]:
    with closing(sqlite3.connect(path)) as connection:
        return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _validate_database(path: Path) -> None:
    if not _integrity_ok(path):
        raise HTTPException(status_code=400, detail="The backup database failed its integrity check")
    missing = REQUIRED_TABLES - _table_names(path)
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"The backup database is missing required tables: {', '.join(sorted(missing))}",
        )


def _validate_staged_attachments(
    database: Path, storage: Path, manifest: dict
) -> None:
    """Reject a backup whose manifest or document rows do not match its files.

    New backups list size and SHA-256 for every stored attachment (resumes and
    documents alike). Older version-1 backups have no ``files`` list and keep
    the count-based check, so they still restore when complete.
    """
    declared = manifest.get("storage_files")
    if not isinstance(declared, int) or isinstance(declared, bool) or declared < 0:
        raise HTTPException(status_code=400, detail="The backup manifest has no valid attachment count")

    actual_files = (
        {
            "storage/" + path.relative_to(storage).as_posix(): path
            for path in storage.rglob("*")
            if path.is_file()
        }
        if storage.is_dir()
        else {}
    )
    for name in actual_files:
        parts = name.split("/")
        if len(parts) > 1 and parts[1] in RESERVED_STORAGE_DIRS:
            raise HTTPException(
                status_code=400,
                detail="The backup contains a reserved attachment path",
            )

    expected_files: set[str] | None = None
    declared_files = manifest.get("files")
    if declared_files is not None:
        if not isinstance(declared_files, list) or len(declared_files) != declared:
            raise HTTPException(status_code=400, detail="The backup manifest has invalid attachment metadata")
        expected: set[str] = set()
        for entry in declared_files:
            if not isinstance(entry, dict):
                raise HTTPException(status_code=400, detail="The backup manifest has invalid attachment metadata")
            name = entry.get("path")
            size = entry.get("size")
            digest = entry.get("sha256")
            if (
                not isinstance(name, str)
                or not isinstance(size, int)
                or isinstance(size, bool)
                or size < 0
                or not isinstance(digest, str)
                or len(digest) != 64
            ):
                raise HTTPException(status_code=400, detail="The backup manifest has invalid attachment metadata")
            try:
                parts = _safe_member(name)
            except HTTPException as error:
                raise HTTPException(status_code=400, detail="The backup contains an unsafe attachment name") from error
            if not parts or parts[0] != "storage" or (
                len(parts) > 1 and parts[1] in RESERVED_STORAGE_DIRS
            ):
                raise HTTPException(status_code=400, detail="The backup contains an unsafe attachment name")
            normalized = "/".join(parts)
            expected.add(normalized)
            target = storage.joinpath(*parts[1:])
            if not target.is_file():
                raise HTTPException(status_code=400, detail="The backup is missing an attachment")
            if target.stat().st_size != size:
                raise HTTPException(status_code=400, detail="An attachment in the backup has the wrong size")
            if not hmac.compare_digest(_sha256_file(target).lower(), digest.lower()):
                raise HTTPException(status_code=400, detail="An attachment in the backup failed its integrity check")
        if set(actual_files) != expected:
            raise HTTPException(status_code=400, detail="The backup attachments do not match its manifest")
        expected_files = expected
    elif len(actual_files) != declared:
        # Legacy manifest (no per-file hashes): keep the original count check.
        raise HTTPException(
            status_code=400,
            detail=(
                "The backup is incomplete: the manifest lists "
                f"{declared} attachment(s) but the archive contains {len(actual_files)}"
            ),
        )

    def check_reference(kind: str, row_id: int, file_path: str, size_bytes: int | None = None) -> None:
        try:
            parts = _safe_member(str(file_path))
        except HTTPException as error:
            raise HTTPException(
                status_code=400,
                detail=f"The backup has an unsafe {kind} path ({kind} {row_id})",
            ) from error
        if not parts or parts[0] in RESERVED_STORAGE_DIRS:
            raise HTTPException(
                status_code=400,
                detail=f"The backup uses a reserved {kind} path ({kind} {row_id})",
            )
        normalized = "storage/" + "/".join(parts)
        if expected_files is not None and normalized not in expected_files:
            raise HTTPException(
                status_code=400,
                detail=f"The backup is missing the attachment for {kind} {row_id}",
            )
        target = storage.joinpath(*parts)
        if not target.is_file():
            raise HTTPException(
                status_code=400,
                detail=f"The backup is missing the file for {kind} {row_id}",
            )
        if size_bytes is not None and size_bytes >= 0 and target.stat().st_size != size_bytes:
            raise HTTPException(
                status_code=400,
                detail=f"The attachment for {kind} {row_id} has the wrong size",
            )

    with closing(sqlite3.connect(database)) as connection:
        documents = connection.execute(
            "SELECT id, file_path, size_bytes FROM application_document"
        ).fetchall()
        resumes = connection.execute("SELECT id, file_path FROM resume").fetchall()
    for document_id, file_path, size_bytes in documents:
        check_reference("document", int(document_id), str(file_path), int(size_bytes))
    for resume_id, file_path in resumes:
        check_reference("resume", int(resume_id), str(file_path))


def _upgrade_database(path: Path) -> None:
    """Apply pending migrations to a restored snapshot before it goes live."""
    if "alembic_version" not in _table_names(path):
        # Databases created straight from the SQLAlchemy metadata (tests) are
        # already current but have no revision table; there is nothing to run.
        _validate_database(path)
        return

    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["db_url"] = f"sqlite:///{path.as_posix()}"
    try:
        command.upgrade(config, "head")
    except Exception as error:  # Alembic raises its own error hierarchy.
        raise HTTPException(
            status_code=400,
            detail=f"The backup database could not be migrated to this version: {error}",
        ) from error
    finally:
        # Alembic builds and drops its own engine; on Windows that connection
        # can keep the staged SQLite file open until garbage collection.
        gc.collect()
    _validate_database(path)


@contextmanager
def _restore_lock(directory: Path, busy_detail: str = "Another restore is already running; nothing was changed"):
    """Serialize restores (and backups) across processes/threads."""
    directory.mkdir(parents=True, exist_ok=True)
    handle = (directory / ".lock").open("a+b")
    acquired = False
    try:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except OSError as error:
            raise HTTPException(
                status_code=409,
                detail=busy_detail,
            ) from error
        yield
    finally:
        if acquired:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


# --------------------------------------------------------------------------- #
# Backup
# --------------------------------------------------------------------------- #


def build_backup_zip(db: Session, destination: Path) -> dict:
    """Write a validated ZIP and return its manifest."""
    source = database_path(db)
    storage = _storage_root()
    destination.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="jat-backup-") as temporary:
        snapshot = Path(temporary) / BACKUP_DB_NAME
        _snapshot_database(source, snapshot)
        if not _integrity_ok(snapshot):
            raise HTTPException(status_code=500, detail="Could not create a consistent database snapshot")
        counts = _database_counts(snapshot)
        files = list(_storage_entries(storage))
        manifest = {
            "format": BACKUP_FORMAT,
            "version": BACKUP_VERSION,
            "created_at": utcnow().isoformat(),
            "database": BACKUP_DB_NAME,
            "storage_files": 0,
            "counts": counts,
            "files": [],
        }
        skipped = 0
        referenced = _referenced_attachments(db)
        try:
            with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                archive.write(snapshot, BACKUP_DB_NAME)
                for path, name in files:
                    try:
                        # Hash the exact bytes written so a concurrent change
                        # cannot produce a manifest that mismatches the archive.
                        data = path.read_bytes()
                    except OSError:
                        skipped += 1
                        continue
                    manifest["files"].append(
                        {
                            "path": name,
                            "size": len(data),
                            "sha256": hashlib.sha256(data).hexdigest(),
                        }
                    )
                    archive.writestr(name, data)
                if skipped:
                    logger.warning("backup skipped %d unreadable attachment(s)", skipped)
                missing = referenced - {entry["path"] for entry in manifest["files"]}
                if missing:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"The backup is incomplete: {len(missing)} referenced "
                            "attachment(s) could not be read"
                        ),
                    )
                # Count what actually went into the archive, not what was
                # planned, so restore integrity checks are exact.
                manifest["storage_files"] = len(manifest["files"])
                archive.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2))
        except HTTPException:
            destination.unlink(missing_ok=True)
            raise
        except OSError as error:
            destination.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail=f"Could not write the backup: {error}") from error
    return manifest


def build_backup_zip_locked(db: Session, destination: Path) -> dict:
    """Build a backup while holding the same lock as restore/backup swaps."""
    with _restore_lock(_safety_dir(), "Another backup or restore is already running"):
        return build_backup_zip(db, destination)


def create_backup_file(db: Session) -> tuple[Path, dict]:
    directory = _safety_dir()
    name = f"jobappliestracker-backup-{utcnow().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}.zip"
    destination = directory / name
    with _restore_lock(directory, "Another backup or restore is already running; try again shortly"):
        manifest = build_backup_zip(db, destination)
    return destination, manifest


def _prune_safety_backups(directory: Path) -> None:
    backups = sorted(
        (
            path
            for pattern in ("jobappliestracker-backup-*.zip", "pre-restore-*.zip")
            for path in directory.glob(pattern)
            if path.is_file()
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for path in backups[MAX_SAFETY_BACKUPS:]:
        try:
            path.unlink()
        except OSError:
            logger.warning("could not remove an old safety backup")


# --------------------------------------------------------------------------- #
# Restore validation
# --------------------------------------------------------------------------- #


def _safe_member(name: str) -> tuple[str, ...]:
    if not name or "\x00" in name or "\\" in name:
        raise HTTPException(status_code=400, detail="The backup contains an unsafe file path")
    normalized = name.replace("\\", "/")
    parts = tuple(part for part in normalized.split("/") if part not in ("", "."))
    if not parts or normalized.startswith("/") or any(part == ".." for part in parts):
        raise HTTPException(status_code=400, detail="The backup contains an unsafe file path")
    for part in parts:
        if ":" in part or part != part.rstrip(" ."):
            raise HTTPException(status_code=400, detail="The backup contains an unsafe file path")
    return parts


def _read_manifest(archive: zipfile.ZipFile) -> dict:
    try:
        raw = archive.read(MANIFEST_NAME)
        manifest = json.loads(raw.decode("utf-8"))
    except (KeyError, UnicodeDecodeError, ValueError) as error:
        raise HTTPException(status_code=400, detail="The backup manifest is missing or invalid") from error
    if not isinstance(manifest, dict):
        raise HTTPException(status_code=400, detail="The backup manifest is invalid")
    if manifest.get("format") != BACKUP_FORMAT:
        raise HTTPException(status_code=400, detail="This ZIP is not a JobAppliesTracker backup")
    version = manifest.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version != BACKUP_VERSION:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported backup version: {version!r}. This app reads version {BACKUP_VERSION}.",
        )
    created_at = manifest.get("created_at")
    if not isinstance(created_at, str):
        raise HTTPException(status_code=400, detail="The backup manifest has no creation date")
    try:
        datetime.fromisoformat(created_at)
    except ValueError as error:
        raise HTTPException(status_code=400, detail="The backup creation date is invalid") from error
    return manifest


def _extract_archive(archive: zipfile.ZipFile, destination: Path) -> int:
    """Extract every member with explicit validation and size accounting."""
    members = archive.infolist()
    if len(members) > MAX_MEMBERS:
        raise HTTPException(status_code=400, detail="The backup contains too many files")

    total = 0
    names: set[str] = set()
    for member in members:
        parts = _safe_member(member.filename)
        normalized = "/".join(parts)
        if normalized in names:
            raise HTTPException(status_code=400, detail="The backup contains duplicate file names")
        names.add(normalized)

        mode = member.external_attr >> 16
        if mode and stat.S_ISLNK(mode):
            raise HTTPException(status_code=400, detail="The backup contains a symbolic link")
        file_type = mode & 0o170000
        if file_type and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            raise HTTPException(status_code=400, detail="The backup contains a non-regular file")
        if not parts:
            continue
        if member.file_size < 0 or total + member.file_size > MAX_UNCOMPRESSED_BYTES:
            raise HTTPException(status_code=400, detail="The backup is too large to restore")

        target = destination.joinpath(*parts)
        if member.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        written = 0
        try:
            with archive.open(member) as source, target.open("wb") as handle:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    total += len(chunk)
                    if total > MAX_UNCOMPRESSED_BYTES:
                        raise HTTPException(
                            status_code=400, detail="The backup expands to more data than allowed"
                        )
                    handle.write(chunk)
        except (zipfile.BadZipFile, RuntimeError) as error:
            raise HTTPException(status_code=400, detail="The backup archive is corrupt") from error
        if written != member.file_size:
            raise HTTPException(status_code=400, detail="The backup archive is truncated")
    return total


def _validate_archive_names(archive: zipfile.ZipFile) -> None:
    names = {"/".join(_safe_member(member.filename)) for member in archive.infolist()}
    if MANIFEST_NAME not in names or BACKUP_DB_NAME not in names:
        raise HTTPException(
            status_code=400,
            detail="The backup must contain manifest.json and jobappliestracker.db",
        )
    for name in names:
        if name in (MANIFEST_NAME, BACKUP_DB_NAME):
            continue
        if not name.startswith("storage/") or name == "storage":
            raise HTTPException(status_code=400, detail=f"Unexpected file in backup: {name}")


def _stage_upload(upload: UploadFile) -> Path:
    handle = tempfile.NamedTemporaryFile(prefix="jat-upload-", suffix=".zip", delete=False)
    destination = Path(handle.name)
    total = 0
    try:
        with handle:
            while True:
                chunk = upload.file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="The backup file is too large")
                handle.write(chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    if total == 0:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="The uploaded backup is empty")
    return destination


# --------------------------------------------------------------------------- #
# Restore
# --------------------------------------------------------------------------- #


def _pending_path() -> Path:
    return _safety_dir() / "pending.json"


def _write_pending(payload: dict) -> None:
    path = _pending_path()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(temporary, path)


def _clear_pending() -> None:
    _pending_path().unlink(missing_ok=True)


def _move_children(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for entry in source.iterdir():
        if entry.name in RESERVED_STORAGE_DIRS:
            continue
        shutil.move(str(entry), str(destination / entry.name))


def _database_marker(path: Path) -> int | None:
    try:
        with closing(sqlite3.connect(path, timeout=10)) as connection:
            row = connection.execute("PRAGMA user_version").fetchone()
            return int(row[0]) if row else None
    except sqlite3.Error:
        return None


def _set_database_marker(path: Path, marker: int) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(f"PRAGMA user_version = {marker}")
        connection.commit()


def _clear_children(directory: Path) -> None:
    for entry in directory.iterdir():
        if entry.name in RESERVED_STORAGE_DIRS:
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink(missing_ok=True)


def _rollback_storage(storage: Path, quarantine: Path) -> None:
    if not quarantine.is_dir():
        return
    try:
        _clear_children(storage)
        _move_children(quarantine, storage)
    except OSError:
        logger.error("restore rollback could not move the old attachments back")


def _rollback_partial_move(storage: Path, quarantine: Path, moved: list[str]) -> None:
    """Undo a swap interrupted while old entries were still being moved."""
    for name in moved:
        source = quarantine / name
        if not source.exists():
            continue
        destination = storage / name
        try:
            if destination.exists():
                if destination.is_dir() and not destination.is_symlink():
                    shutil.rmtree(destination)
                else:
                    destination.unlink()
            shutil.move(str(source), str(destination))
        except OSError:
            logger.error("restore rollback could not move an attachment back")


def recover_pending_restore() -> bool:
    """Finish or undo a restore interrupted by a crash.

    Called on startup. The marker records how far the swap got: old entries are
    journaled before each move, and a token written into the restored database
    tells the recovery whether the new database is already live. That makes it
    safe to roll back attachments when the database was not replaced, and to
    keep both when it was.
    """
    storage = settings.storage_path
    pending_path = storage / ".restore-backups" / "pending.json"
    if not pending_path.is_file():
        return False
    try:
        pending = json.loads(pending_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("restore marker unreadable; left in place")
        return False
    if not isinstance(pending, dict):
        logger.warning("restore marker invalid; left in place")
        return False

    quarantine = pending.get("quarantine")
    work = pending.get("work")
    phase = pending.get("phase")
    database = pending.get("database")
    if not isinstance(quarantine, str) or not isinstance(work, str):
        logger.warning("restore marker incomplete; left in place")
        return False

    expected_database = settings.sqlite_path
    if (
        expected_database is None
        or not isinstance(database, str)
        or Path(database).resolve() != expected_database
    ):
        logger.warning("restore marker belongs to another database; left in place")
        return False

    quarantine_path = (storage / quarantine).resolve()
    work_path = (storage / work).resolve()
    safety_root = (storage / ".restore-backups").resolve()
    if safety_root not in quarantine_path.parents or safety_root not in work_path.parents:
        logger.warning("restore marker points outside the backup directory; left in place")
        return False

    if phase == "prepared":
        pass
    elif phase == "moving-old":
        moved = pending.get("moved")
        if not isinstance(moved, list):
            mover: list[str] = []
        else:
            mover = [name for name in moved if isinstance(name, str)]
        _rollback_partial_move(storage, quarantine_path, mover)
    elif phase == "storage-swapped":
        _rollback_storage(storage, quarantine_path)
    elif phase == "storage-ready":
        marker = pending.get("marker")
        live_marker = _database_marker(expected_database)
        if not isinstance(marker, int) or live_marker != marker:
            _rollback_storage(storage, quarantine_path)
    elif phase not in ("database-replaced", "completed"):
        logger.warning("restore marker has an unknown phase; left in place")
        return False

    shutil.rmtree(work_path, ignore_errors=True)
    shutil.rmtree(quarantine_path, ignore_errors=True)
    _clear_pending()
    logger.info("restore recovery finished (%s)", phase)
    return True


def restore_backup(db: Session, upload: UploadFile) -> dict:
    live_database = database_path(db)
    storage = _storage_root()
    safety_dir = _safety_dir()
    token = uuid4().hex[:12]
    work = safety_dir / f"work-{token}"
    guard = safety_dir / f"quarantine-{token}"
    upload_path = _stage_upload(upload)

    try:
        with _restore_lock(safety_dir):
            work.mkdir(parents=True, exist_ok=False)
            extracted = work / "extracted"
            extracted.mkdir()
            try:
                with zipfile.ZipFile(upload_path) as archive:
                    _validate_archive_names(archive)
                    manifest = _read_manifest(archive)
                    _extract_archive(archive, extracted)
            except zipfile.BadZipFile as error:
                raise HTTPException(status_code=400, detail="The uploaded file is not a valid ZIP") from error

            staged_database = extracted / BACKUP_DB_NAME
            staged_storage = extracted / "storage"
            _validate_database(staged_database)
            _upgrade_database(staged_database)
            _validate_staged_attachments(staged_database, staged_storage, manifest)
            counts = _database_counts(staged_database)

            # Keep a recoverable copy of what is live right now. It also gives
            # the user a way back after a mistaken restore.
            safety_name = f"pre-restore-{utcnow().strftime('%Y%m%d-%H%M%S')}-{token}.zip"
            safety_path = safety_dir / safety_name
            build_backup_zip(db, safety_path)

            marker = int(token, 16) % 2_147_483_647
            _set_database_marker(staged_database, marker)
            base_pending = {
                "quarantine": f".restore-backups/quarantine-{token}",
                "work": f".restore-backups/work-{token}",
                "safety": safety_name,
                "database": str(live_database),
                "marker": marker,
            }
            _write_pending({**base_pending, "phase": "prepared", "moved": []})

            moved: list[str] = []
            all_old_moved = False
            try:
                guard.mkdir(parents=True, exist_ok=False)
                for entry in storage.iterdir():
                    if entry.name in RESERVED_STORAGE_DIRS:
                        continue
                    _write_pending(
                        {**base_pending, "phase": "moving-old", "moved": [*moved, entry.name]}
                    )
                    shutil.move(str(entry), str(guard / entry.name))
                    moved.append(entry.name)
                all_old_moved = True
                _write_pending({**base_pending, "phase": "storage-swapped", "moved": moved})
                if staged_storage.is_dir():
                    _move_children(staged_storage, storage)
                _write_pending({**base_pending, "phase": "storage-ready", "moved": moved})
            except OSError as error:
                if all_old_moved:
                    _rollback_storage(storage, guard)
                else:
                    # Only some old entries moved: put those back without
                    # touching the ones that never left the storage folder.
                    _rollback_partial_move(storage, guard, moved)
                raise HTTPException(status_code=500, detail=f"Could not replace attachments: {error}") from error

            try:
                with closing(sqlite3.connect(staged_database, timeout=30)) as source:
                    with closing(sqlite3.connect(live_database, timeout=30)) as target:
                        source.backup(target)
            except sqlite3.Error as error:
                _rollback_storage(storage, guard)
                raise HTTPException(
                    status_code=409,
                    detail=f"Could not replace the database; the previous attachments were restored: {error}",
                ) from error

            _write_pending({**base_pending, "phase": "database-replaced", "moved": moved})
            shutil.rmtree(guard, ignore_errors=True)
            shutil.rmtree(work, ignore_errors=True)
            _clear_pending()
            _prune_safety_backups(safety_dir)
            return {
                "restored": True,
                "manifest": _public_manifest(manifest),
                "counts": counts,
                "integrity": "sha256" if isinstance(manifest.get("files"), list) else "legacy-count",
                "safety_backup": safety_name,
            }
    finally:
        upload_path.unlink(missing_ok=True)
        if not _pending_path().exists():
            shutil.rmtree(work, ignore_errors=True)
            shutil.rmtree(guard, ignore_errors=True)


# --------------------------------------------------------------------------- #
# CSV export
# --------------------------------------------------------------------------- #


def _csv_safe(value: object) -> object:
    if not isinstance(value, str):
        return value
    cleaned = value.replace("\x00", "")
    if cleaned[:1] in ("=", "+", "-", "@"):
        return "'" + cleaned
    return cleaned


def applications_csv(db: Session, *, archived: bool = False) -> str:
    applications = get_applications(db, archived=archived)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for application in applications:
        row = serialize_application(application)
        writer.writerow({key: _csv_safe(row.get(key)) for key in CSV_COLUMNS})
    return buffer.getvalue()
