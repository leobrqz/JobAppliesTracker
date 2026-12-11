import logging
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

import app.services.resume as resume_service
from app.core import storage
from app.core.config import settings
from app.core.database import Base, build_engine
from app.models.resume import Resume
from app.services.resume import delete_resume, reconcile_resume_deletions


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
