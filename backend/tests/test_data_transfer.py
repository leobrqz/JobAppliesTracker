import csv
import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, build_engine, get_db
from app.main import app
from app.models.job_platform import JobPlatform


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    from app.core.config import settings

    storage = tmp_path / "storage"
    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage))

    engine = build_engine(f"sqlite:///{tmp_path / 'data.db'}")
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)
    with TestingSession() as db:
        db.add(JobPlatform(name="Direct", registered_at=datetime(2026, 1, 1)))
        db.commit()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def _create(client: TestClient, **overrides) -> dict:
    payload = {
        "platform_id": 1,
        "job_title": "Backend Developer",
        "company": "Acme",
        "current_stage": "application",
        "status": "active",
        "applied_at": "2026-01-05",
    }
    payload.update(overrides)
    response = client.post("/api/applications/", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _backup(client: TestClient) -> bytes:
    response = client.get("/api/data/backup")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    return response.content


def test_csv_export_uses_stable_columns_and_neutralizes_formulas(client: TestClient):
    _create(client, company="=HYPERLINK(\"https://evil.test\")", job_title="Analyst")
    response = client.get("/api/data/export.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment; filename=\"applications.csv\"" in response.headers["content-disposition"]

    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert len(rows) == 1
    assert rows[0]["job_title"] == "Analyst"
    assert rows[0]["company"].startswith("'=")
    assert set(rows[0]) == {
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
    }


def test_backup_contains_manifest_database_and_attachments(client: TestClient):
    application = _create(client)
    upload = client.post(
        "/api/resumes/",
        data={"name": "Main CV", "description": "primary"},
        files={"file": ("cv.txt", b"resume-bytes", "text/plain")},
    )
    assert upload.status_code == 201, upload.text

    payload = _backup(client)
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        manifest = json.loads(archive.read("manifest.json"))
        assert "jobappliestracker.db" in names
        assert any(name.startswith("storage/resumes/") for name in names)
        assert manifest["format"] == "jobappliestracker-backup"
        assert manifest["version"] == 1
        assert manifest["counts"]["applications"] == 1
        assert manifest["counts"]["resumes"] == 1
        datetime.fromisoformat(manifest["created_at"])
        assert application["id"] == 1


def test_restore_round_trip_preserves_database_and_attachments(client: TestClient, tmp_path: Path):
    original = _create(client, company="Original Co")
    upload = client.post(
        "/api/resumes/",
        data={"name": "Original CV"},
        files={"file": ("cv.txt", b"original-bytes", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    backup = _backup(client)

    # Change the live install after the backup: another application appears
    # and the attachment is deleted.
    _create(client, company="Later Co")
    resume_id = upload.json()["id"]
    assert client.delete(f"/api/resumes/{resume_id}").status_code == 204
    assert [row["company"] for row in client.get("/api/applications/").json()] == ["Later Co", "Original Co"]

    response = client.post(
        "/api/data/restore",
        files={"backup": ("backup.zip", backup, "application/zip")},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["restored"] is True
    assert result["counts"]["applications"] == 1
    assert result["safety_backup"].startswith("pre-restore-")

    applications = client.get("/api/applications/").json()
    assert [row["company"] for row in applications] == ["Original Co"]
    resumes = client.get("/api/resumes/").json()
    assert [row["name"] for row in resumes] == ["Original CV"]
    download = client.get(f"/api/resumes/{resumes[0]['id']}/download")
    assert download.status_code == 200
    assert download.content == b"original-bytes"

    safety = tmp_path / "storage" / ".restore-backups" / result["safety_backup"]
    assert safety.is_file()
    with zipfile.ZipFile(safety) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["counts"]["applications"] == 2


def test_restore_rejects_path_traversal_without_touching_live_data(client: TestClient):
    _create(client)
    valid = _backup(client)
    with zipfile.ZipFile(io.BytesIO(valid)) as source:
        database = source.read("jobappliestracker.db")
        manifest = source.read("manifest.json")

    malicious = io.BytesIO()
    with zipfile.ZipFile(malicious, "w") as archive:
        archive.writestr("manifest.json", manifest)
        archive.writestr("jobappliestracker.db", database)
        archive.writestr("../escaped.txt", "nope")

    response = client.post(
        "/api/data/restore",
        files={"backup": ("backup.zip", malicious.getvalue(), "application/zip")},
    )
    assert response.status_code == 400
    assert "unsafe" in response.json()["detail"].lower()
    assert client.get("/api/applications/").status_code == 200
    assert len(client.get("/api/applications/").json()) == 1


def test_restore_rejects_invalid_archives_and_keeps_live_data(client: TestClient):
    _create(client)

    missing_manifest = io.BytesIO()
    with zipfile.ZipFile(missing_manifest, "w") as archive:
        archive.writestr("jobappliestracker.db", b"not a database")
    response = client.post(
        "/api/data/restore",
        files={"backup": ("backup.zip", missing_manifest.getvalue(), "application/zip")},
    )
    assert response.status_code == 400

    response = client.post(
        "/api/data/restore",
        files={"backup": ("backup.zip", b"plain text", "application/zip")},
    )
    assert response.status_code == 400

    assert len(client.get("/api/applications/").json()) == 1


def test_dashboard_reports_conversion_time_and_no_response(client: TestClient):
    offered = _create(client, company="Offered", status="offered")
    _create(client, company="Silent")
    response = client.post(
        f"/api/applications/{offered['id']}/history",
        json={"stage": "screening", "date": "2026-01-08T10:00:00"},
    )
    assert response.status_code == 201, response.text

    summary = client.get("/api/dashboard/summary").json()
    assert summary["total_applications"] == 2
    assert summary["total_offers"] == 1
    assert summary["conversion_rate"] == 50.0
    assert summary["response_rate"] == 50.0
    assert summary["total_no_response"] == 1
    assert summary["avg_days_to_response"] == 3.4


def _prepare_recovery(tmp_path: Path, monkeypatch, *, phase: str, marker: int, live_marker: int):
    import sqlite3

    from app.core.config import settings

    storage = tmp_path / "recovery-storage"
    backups = storage / ".restore-backups"
    work = backups / "work-test"
    quarantine = backups / "quarantine-test"
    storage.mkdir()
    work.mkdir(parents=True)
    quarantine.mkdir()
    database = tmp_path / "recovery.db"
    with sqlite3.connect(database) as connection:
        connection.execute(f"PRAGMA user_version = {live_marker}")
        connection.commit()

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage))
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{database.as_posix()}")
    pending = {
        "phase": phase,
        "quarantine": ".restore-backups/quarantine-test",
        "work": ".restore-backups/work-test",
        "database": str(database),
        "marker": marker,
        "moved": ["moved.txt", "not-yet.txt"],
    }
    (backups / "pending.json").write_text(json.dumps(pending), encoding="utf-8")
    return storage, quarantine


def test_recovery_rolls_back_a_partial_storage_move_without_losing_files(tmp_path, monkeypatch):
    from app.services.data_transfer import recover_pending_restore

    storage, quarantine = _prepare_recovery(
        tmp_path, monkeypatch, phase="moving-old", marker=111, live_marker=0
    )
    (storage / "keep.txt").write_text("keep", encoding="utf-8")
    (quarantine / "moved.txt").write_text("moved", encoding="utf-8")

    assert recover_pending_restore() is True
    assert (storage / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert (storage / "moved.txt").read_text(encoding="utf-8") == "moved"
    assert not (storage / ".restore-backups" / "pending.json").exists()


def test_recovery_keeps_new_attachments_when_database_was_replaced(tmp_path, monkeypatch):
    from app.services.data_transfer import recover_pending_restore

    storage, quarantine = _prepare_recovery(
        tmp_path, monkeypatch, phase="storage-ready", marker=222, live_marker=222
    )
    (storage / "new.txt").write_text("new", encoding="utf-8")
    (quarantine / "old.txt").write_text("old", encoding="utf-8")

    assert recover_pending_restore() is True
    assert (storage / "new.txt").read_text(encoding="utf-8") == "new"
    assert not (storage / "old.txt").exists()


def test_recovery_restores_old_attachments_when_database_was_not_replaced(tmp_path, monkeypatch):
    from app.services.data_transfer import recover_pending_restore

    storage, quarantine = _prepare_recovery(
        tmp_path, monkeypatch, phase="storage-ready", marker=333, live_marker=0
    )
    (storage / "new.txt").write_text("new", encoding="utf-8")
    (quarantine / "old.txt").write_text("old", encoding="utf-8")

    assert recover_pending_restore() is True
    assert (storage / "old.txt").read_text(encoding="utf-8") == "old"
    assert not (storage / "new.txt").exists()


def test_restore_failure_mid_swap_keeps_every_existing_attachment(client: TestClient, tmp_path, monkeypatch):
    from app.services import data_transfer

    _create(client)
    upload = client.post(
        "/api/resumes/",
        data={"name": "Kept CV"},
        files={"file": ("cv.txt", b"kept-bytes", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    (tmp_path / "storage" / "extra.txt").write_text("extra", encoding="utf-8")
    backup = _backup(client)

    real_move = data_transfer.shutil.move
    calls = 0

    def flaky_move(source, destination):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated disk full")
        return real_move(source, destination)

    monkeypatch.setattr(data_transfer.shutil, "move", flaky_move)
    response = client.post(
        "/api/data/restore",
        files={"backup": ("backup.zip", backup, "application/zip")},
    )

    assert response.status_code == 500
    assert (tmp_path / "storage" / "extra.txt").read_text(encoding="utf-8") == "extra"
    resumes = client.get("/api/resumes/").json()
    assert [row["name"] for row in resumes] == ["Kept CV"]
    assert client.get(f"/api/resumes/{resumes[0]['id']}/download").content == b"kept-bytes"


def test_upgrading_a_migrated_backup_releases_the_staged_file(tmp_path):
    import os
    import subprocess
    import sys

    from app.services.data_transfer import _upgrade_database

    backend = Path(__file__).resolve().parent.parent
    database = tmp_path / "migrated.db"
    result = subprocess.run(
        [sys.executable, "-m", "app.cli", "init"],
        cwd=backend,
        env={**os.environ, "DATABASE_URL": f"sqlite:///{database.as_posix()}"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr

    _upgrade_database(database)
    database.unlink()  # Windows: fails if Alembic still holds the file open.
