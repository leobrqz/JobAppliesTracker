import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

import app.services.resume as resume_service
from app.core import storage
from app.core.config import settings
from app.core.database import Base, build_engine
from app.models.resume import Resume
from app.services.resume import (
    _database_identity,
    delete_resume,
    reconcile_resume_deletions,
    upload_resume,
)


@pytest.fixture()
def resume_env(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage"))
    engine = build_engine(f"sqlite:///{tmp_path / 'resumes.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)

    db = Session()
    stored = storage.save_file("resumes/cv.pdf", b"%PDF fictional")
    resume = Resume(name="CV", file_path=stored)
    db.add(resume)
    db.commit()
    db.refresh(resume)

    yield db, resume, Session, engine

    db.close()
    engine.dispose()


def _journals() -> list[Path]:
    directory = settings.storage_path / resume_service.DELETION_DIR_NAME
    return sorted(directory.glob("*.json")) if directory.is_dir() else []


def test_commit_failure_restores_the_file(resume_env, monkeypatch):
    db, resume, _Session, _engine = resume_env
    original = Path(storage.get_file_path(resume.file_path))

    real_commit = db.commit

    def failing_commit():
        raise RuntimeError("commit failed")

    db.commit = failing_commit
    try:
        with pytest.raises(RuntimeError):
            delete_resume(db, resume.id)
    finally:
        db.commit = real_commit

    assert db.query(Resume).filter(Resume.id == resume.id).first() is not None
    assert original.read_bytes() == b"%PDF fictional"
    assert _journals() == []


def test_commit_and_restore_failures_are_reconciled_after_restart(resume_env, monkeypatch):
    db, resume, Session, _engine = resume_env
    original_path = Path(storage.get_file_path(resume.file_path))
    real_replace = resume_service.os.replace
    calls = {"count": 0}

    def flaky_replace(source, destination):
        calls["count"] += 1
        # journal write, quarantine move, then fail the restore after rollback
        if calls["count"] == 3:
            raise PermissionError("restore blocked")
        return real_replace(source, destination)

    real_commit = db.commit
    resume_service.os.replace = flaky_replace

    def failing_commit():
        raise RuntimeError("commit failed")

    db.commit = failing_commit
    try:
        with pytest.raises(RuntimeError):
            delete_resume(db, resume.id)
    finally:
        db.commit = real_commit
        resume_service.os.replace = real_replace

    assert db.query(Resume).filter(Resume.id == resume.id).first() is not None
    assert not original_path.exists()
    assert len(_journals()) == 1

    # Simulate the next startup with a fresh session.
    with Session() as restarted:
        reconcile_resume_deletions(restarted)

    assert original_path.read_bytes() == b"%PDF fictional"
    assert _journals() == []


def test_cleanup_failure_is_logged_and_reconciled_later(resume_env, monkeypatch, caplog):
    db, resume, Session, _engine = resume_env
    real_unlink = resume_service._unlink
    resume_service._unlink = lambda _path: False
    try:
        with caplog.at_level(logging.WARNING, logger="app.services.resume"):
            assert delete_resume(db, resume.id) is True
    finally:
        resume_service._unlink = real_unlink

    assert db.query(Resume).filter(Resume.id == resume.id).first() is None
    assert len(_journals()) == 1
    assert "cleanup failed" in caplog.text

    with Session() as restarted:
        assert reconcile_resume_deletions(restarted) == 1
        assert reconcile_resume_deletions(restarted) == 0

    assert _journals() == []


def _journal_dir() -> Path:
    return settings.storage_path / resume_service.DELETION_DIR_NAME


def _write_journal(entry: dict, token: str = "a" * 32) -> Path:
    directory = _journal_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{token}.json"
    path.write_text(json.dumps(entry), encoding="utf-8")
    return path


def test_malicious_journal_never_touches_files_outside_storage(resume_env, tmp_path):
    db, _resume, _Session, _engine = resume_env
    victim = tmp_path / "outside.txt"
    victim.write_text("keep me", encoding="utf-8")

    entry = {
        "resume_id": 999,
        "stored_path": str(victim),
        "quarantine": f"../../{victim.name}",
        "database": _database_identity(db),
    }
    journal = _write_journal(entry, token="b" * 32)

    assert reconcile_resume_deletions(db) == 0
    assert victim.read_text(encoding="utf-8") == "keep me"
    assert journal.exists()


def test_journal_from_another_database_is_ignored(resume_env):
    db, _resume, _Session, _engine = resume_env
    directory = _journal_dir()
    directory.mkdir(parents=True, exist_ok=True)
    token = "c" * 32
    quarantine = directory / f"{token}.bin"
    quarantine.write_bytes(b"other database")

    entry = {
        "resume_id": 999,
        "stored_path": "resumes/gone.pdf",
        "quarantine": quarantine.name,
        "database": "0" * 64,
    }
    journal = _write_journal(entry, token=token)

    assert reconcile_resume_deletions(db) == 0
    assert quarantine.exists()
    assert journal.exists()

    entry["database"] = _database_identity(db)
    journal.write_text(json.dumps(entry), encoding="utf-8")
    assert reconcile_resume_deletions(db) == 1
    assert not quarantine.exists()
    assert not journal.exists()


def test_resume_upload_cannot_write_into_the_journal_directory(resume_env):
    db, _resume, _Session, _engine = resume_env
    resume = upload_resume(db, name=".resume-deletions/payload.json", description=None, data=b"{}")

    assert resume.file_path.startswith("resumes/")
    assert not (_journal_dir() / "payload.json").exists()


def test_reconcile_skips_while_another_process_holds_the_lock(resume_env):
    db, _resume, _Session, _engine = resume_env
    directory = _journal_dir()
    directory.mkdir(parents=True, exist_ok=True)
    token = "d" * 32
    quarantine = directory / f"{token}.bin"
    quarantine.write_bytes(b"orphan")
    journal = _write_journal(
        {
            "resume_id": 999,
            "stored_path": "resumes/gone.pdf",
            "quarantine": quarantine.name,
            "database": _database_identity(db),
        },
        token=token,
    )

    backend = Path(__file__).resolve().parent.parent
    script = """
from app.services.resume import _deletion_lock, _deletion_dir
with _deletion_lock(_deletion_dir()):
    print("locked", flush=True)
    import time
    time.sleep(10)
"""
    environment = {
        **os.environ,
        "PYTHONPATH": str(backend),
        "STORAGE_DIR": str(settings.storage_path),
        "DATABASE_URL": f"sqlite:///{(settings.storage_path.parent / 'locktest.db').as_posix()}",
    }
    process = subprocess.Popen(
        [sys.executable, "-c", script],
        cwd=backend,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout is not None
        assert process.stdout.readline().strip() == "locked"

        assert reconcile_resume_deletions(db) == 0
        assert journal.exists()
        assert quarantine.exists()
    finally:
        process.kill()
        process.wait(timeout=10)

    assert reconcile_resume_deletions(db) == 1
    assert not journal.exists()
    assert not quarantine.exists()


def test_lock_covers_move_and_commit_between_processes(resume_env, tmp_path):
    db, resume, Session, engine = resume_env
    resume_id = resume.id
    original = Path(storage.get_file_path(resume.file_path))
    db_url = str(engine.url)
    marker = tmp_path / "moved.marker"
    release = tmp_path / "release.marker"
    backend = Path(__file__).resolve().parent.parent
    environment = {
        **os.environ,
        "PYTHONPATH": str(backend),
        "STORAGE_DIR": str(settings.storage_path),
    }

    paused_delete = """
import sys, time
from pathlib import Path
from sqlalchemy.orm import sessionmaker
from app.core.database import build_engine
from app.services.resume import delete_resume

db_url, marker, release = sys.argv[1], sys.argv[2], sys.argv[3]
Session = sessionmaker(bind=build_engine(db_url), autoflush=False, expire_on_commit=False)
with Session() as db:
    real_commit = db.commit
    def paused_commit():
        Path(marker).write_text("moved")
        while not Path(release).exists():
            time.sleep(0.05)
        real_commit()
    db.commit = paused_commit
    delete_resume(db, 1)
print("done")
"""
    reconciler = """
import json, sys
from sqlalchemy.orm import sessionmaker
from app.core.database import build_engine
from app.services.resume import _deletion_dir, reconcile_resume_deletions

Session = sessionmaker(bind=build_engine(sys.argv[1]), autoflush=False, expire_on_commit=False)
with Session() as db:
    resolved = reconcile_resume_deletions(db)
print(json.dumps({"resolved": resolved, "journals": len(list(_deletion_dir().glob("*.json")))}))
"""

    deleting = subprocess.Popen(
        [sys.executable, "-c", paused_delete, db_url, str(marker), str(release)],
        cwd=backend,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.time() + 15
        while not marker.exists() and time.time() < deadline:
            time.sleep(0.05)
        assert marker.exists(), deleting.stderr.read() if deleting.stderr else "delete did not move the file"

        other_process = subprocess.run(
            [sys.executable, "-c", reconciler, db_url],
            cwd=backend,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert other_process.returncode == 0, other_process.stderr
        observed = json.loads(other_process.stdout.strip().splitlines()[-1])
        assert observed == {"resolved": 0, "journals": 1}
        assert not original.exists()

        release.write_text("continue")
        stdout, stderr = deleting.communicate(timeout=30)
        assert deleting.returncode == 0, stderr or stdout
    finally:
        if deleting.poll() is None:
            deleting.kill()
            deleting.wait(timeout=10)

    db.expire_all()
    assert db.query(Resume).filter(Resume.id == resume_id).first() is None
    assert not list(_journal_dir().glob("*.json"))
    assert not original.exists()
