from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, build_engine, get_db
from app.main import app
from app.models.job_platform import JobPlatform


@pytest.fixture()
def client(tmp_path: Path):
    engine = build_engine(f"sqlite:///{tmp_path / 'api.db'}")
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)

    with TestingSession() as db:
        db.add(JobPlatform(name="Direct", registered_at=__import__("datetime").datetime(2026, 1, 1)))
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


def test_update_status_endpoint_reports_version_and_portable_flag(client: TestClient):
    response = client.get("/api/update/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["current_version"] == "0.3.2"
    assert payload["portable"] is False
    assert payload["platform"] == "windows-x64"
    assert payload["releases_url"] == "https://github.com/leobrqz/JobAppliesTracker/releases"


def _create(client: TestClient, **overrides) -> dict:
    payload = {
        "platform_id": 1,
        "job_title": "Backend Developer",
        "company": "Acme",
        "current_stage": "application",
        "status": "active",
        "applied_at": "2026-01-05",
        "work_mode": "remoto",
        "contract_type": "CLT",
    }
    payload.update(overrides)
    response = client.post("/api/applications/", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_only_sqlite_urls_are_accepted():
    from app.core.config import normalize_database_url

    backend_dir = Path(__file__).resolve().parent.parent
    assert normalize_database_url("job.db") == f"sqlite:///{(backend_dir / 'job.db').as_posix()}"
    assert normalize_database_url("sqlite:///job.db") == f"sqlite:///{(backend_dir / 'job.db').as_posix()}"
    assert normalize_database_url(":memory:") == "sqlite:///:memory:"
    with pytest.raises(ValueError):
        normalize_database_url("postgresql://user:pass@localhost/jobtracker")


def test_default_database_path_does_not_depend_on_cwd(tmp_path: Path):
    import os
    import subprocess
    import sys

    backend_dir = Path(__file__).resolve().parent.parent
    environment = {key: value for key, value in os.environ.items() if key != "DATABASE_URL"}
    environment["PYTHONPATH"] = str(backend_dir)
    command = [
        sys.executable,
        "-c",
        "from app.core.config import settings; print(settings.sqlite_path)",
    ]

    outputs = []
    for cwd in (backend_dir, backend_dir.parent, tmp_path):
        result = subprocess.run(command, cwd=cwd, env=environment, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        outputs.append(result.stdout.strip())

    assert len(set(outputs)) == 1
    assert Path(outputs[0]) == backend_dir / "jobappliestracker.db"


def test_work_mode_is_normalized_and_returned(client: TestClient):
    application = _create(client)
    assert application["work_mode"] == "remote"

    patched = client.patch(f"/api/applications/{application['id']}", json={"work_mode": "presencial"})
    assert patched.status_code == 200
    assert patched.json()["work_mode"] == "onsite"

    invalid = client.patch(f"/api/applications/{application['id']}", json={"work_mode": "anywhere"})
    assert invalid.status_code == 422


def test_search_and_work_mode_filters(client: TestClient):
    _create(client, company="São Paulo Tech", job_title="Pessoa Desenvolvedora")
    _create(client, company="Globex", job_title="Designer", work_mode="hibrido")

    by_text = client.get("/api/applications/", params={"q": "sao paulo"}).json()
    assert len(by_text) == 1
    assert by_text[0]["company"] == "São Paulo Tech"

    by_mode = client.get("/api/applications/", params={"work_mode": "hybrid"}).json()
    assert [row["company"] for row in by_mode] == ["Globex"]


def test_meta_endpoint_and_stage_history(client: TestClient):
    application = _create(client, current_stage="screening")
    history = client.get(f"/api/applications/{application['id']}/history").json()
    assert [entry["stage"] for entry in history] == ["screening"]

    moved = client.post(
        f"/api/applications/{application['id']}/history",
        json={"stage": "interview", "date": "2026-01-10T10:00:00"},
    )
    assert moved.status_code == 201

    meta = client.get("/api/meta").json()
    assert meta["work_modes"] == ["remote", "hybrid", "onsite"]
    counts = {row["name"]: row["count"] for row in meta["stages"]}
    assert counts["interview"] == 1
    assert counts["screening"] == 0

    stats = client.get("/api/meta/stats").json()
    assert stats["active"] == 1
    assert stats["by_work_mode"]["remote"] == 1


def test_company_migration_keeps_history_rows(tmp_path: Path):
    """The SQLite table rebuild must not cascade-delete stage history."""
    from alembic import command
    from alembic.config import Config
    import sqlalchemy as sa

    backend_dir = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "children.db"
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    config.attributes["db_url"] = f"sqlite:///{db_path}"

    # add_company (which rebuilds the application table) is the next revision.
    command.upgrade(config, "c84706b0babd")

    engine = build_engine(f"sqlite:///{db_path}")
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO job_platform (id, name, registered_at, manual_resume, created_at, updated_at) "
                "VALUES (1, 'Direct', CURRENT_TIMESTAMP, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO application (id, platform_id, job_title, company, current_stage, status, applied_at, created_at, updated_at) "
                "VALUES (7, 1, 'Analista', 'Initech', 'interview', 'active', '2026-02-01', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO application_history (application_id, stage, date, created_at) "
                "VALUES (7, 'interview', '2026-02-02', CURRENT_TIMESTAMP)"
            )
        )
    command.upgrade(config, "head")

    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT COUNT(*) FROM application")).scalar() == 1
        assert connection.execute(sa.text("SELECT COUNT(*) FROM application_history")).scalar() == 1
        assert connection.execute(sa.text("SELECT COUNT(*) FROM appointment")).scalar() == 0
    engine.dispose()


def test_blank_names_are_rejected_and_company_rename_keeps_applications(client: TestClient):
    company = client.post("/api/companies/", json={"name": "Umbrella"}).json()
    application = _create(client, company="Umbrella", company_id=company["id"])

    blank_company = client.patch(f"/api/companies/{company['id']}", json={"name": "   "})
    assert blank_company.status_code == 422
    assert client.get(f"/api/applications/{application['id']}").json()["company"] == "Umbrella"

    blank_platform = client.post(
        "/api/job-platforms/",
        json={"name": "  ", "registered_at": "2026-01-01T00:00:00"},
    )
    assert blank_platform.status_code == 422

    blank_resume = client.post(
        "/api/resumes/",
        data={"name": "   "},
        files={"file": ("cv.pdf", b"%PDF", "application/pdf")},
    )
    assert blank_resume.status_code == 422


def test_optional_fields_and_flags_can_be_cleared(client: TestClient, tmp_path: Path, monkeypatch):
    import shutil

    from app.core.config import settings

    storage_dir = tmp_path / "storage-clear"
    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))
    try:
        company = client.post(
            "/api/companies/", json={"name": "Globex", "website": "https://globex.test"}
        ).json()
        cleared_company = client.patch(f"/api/companies/{company['id']}", json={"website": ""})
        assert cleared_company.status_code == 200
        assert cleared_company.json()["website"] is None

        platform = client.post(
            "/api/job-platforms/",
            json={
                "name": "Board",
                "base_url": "https://board.test",
                "registered_at": "2026-01-01T00:00:00",
                "manual_resume": True,
            },
        ).json()
        cleared_platform = client.patch(
            f"/api/job-platforms/{platform['id']}",
            json={"base_url": "", "manual_resume": False},
        )
        assert cleared_platform.status_code == 200
        assert cleared_platform.json()["base_url"] is None
        assert cleared_platform.json()["manual_resume"] is False

        appointment = client.post(
            "/api/appointments/",
            json={
                "title": "Interview",
                "type": "interview",
                "starts_at": "2026-12-20T10:00:00",
                "ends_at": "2026-12-20T11:00:00",
                "notes": "bring notes",
            },
        ).json()
        cleared_appointment = client.patch(
            f"/api/appointments/{appointment['id']}",
            json={"ends_at": None, "notes": ""},
        )
        assert cleared_appointment.status_code == 200
        assert cleared_appointment.json()["ends_at"] is None
        assert cleared_appointment.json()["notes"] is None

        upload = client.post(
            "/api/resumes/",
            data={"name": "CV", "description": "old description"},
            files={"file": ("cv.pdf", b"%PDF", "application/pdf")},
        ).json()
        cleared_resume = client.patch(f"/api/resumes/{upload['id']}", json={"description": ""})
        assert cleared_resume.status_code == 200
        assert cleared_resume.json()["description"] is None
    finally:
        shutil.rmtree(storage_dir, ignore_errors=True)


def test_editing_history_date_recomputes_current_stage(client: TestClient):
    application = _create(client)  # history: application at 2026-01-05
    added = client.post(
        f"/api/applications/{application['id']}/history",
        json={"stage": "screening", "date": "2026-01-06T10:00:00"},
    )
    assert added.status_code == 201

    history = client.get(f"/api/applications/{application['id']}/history").json()
    assert [entry["stage"] for entry in history] == ["application", "screening"]

    moved_date = client.patch(
        f"/api/applications/{application['id']}/history/{history[0]['id']}",
        json={"date": "2026-01-09T10:00:00"},
    )
    assert moved_date.status_code == 200, moved_date.text
    assert client.get(f"/api/applications/{application['id']}").json()["current_stage"] == "application"


def test_resume_delete_keeps_record_when_file_is_locked(client: TestClient, tmp_path: Path, monkeypatch):
    import shutil

    import app.services.resume as resume_service
    from app.core.config import settings

    storage_dir = tmp_path / "storage-delete"
    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))
    upload = client.post(
        "/api/resumes/",
        data={"name": "Locked CV"},
        files={"file": ("cv.pdf", b"%PDF locked", "application/pdf")},
    )
    assert upload.status_code == 201, upload.text
    resume = upload.json()

    original_replace = resume_service.os.replace

    def locked_replace(*args, **kwargs):
        raise PermissionError("file is locked")

    resume_service.os.replace = locked_replace
    try:
        failed = client.delete(f"/api/resumes/{resume['id']}")
    finally:
        resume_service.os.replace = original_replace

    assert failed.status_code == 409, failed.text
    assert client.get(f"/api/resumes/{resume['id']}").status_code == 200
    assert client.get(f"/api/resumes/{resume['id']}/download").status_code == 200
    assert any(path.is_file() for path in storage_dir.rglob("*"))

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))
    assert client.delete(f"/api/resumes/{resume['id']}").status_code == 204
    assert client.get(f"/api/resumes/{resume['id']}").status_code == 404
    shutil.rmtree(storage_dir, ignore_errors=True)


def test_dashboard_endpoints_work_on_sqlite(client: TestClient):
    first = _create(client, company="Acme", status="offered")
    second = _create(client, company="Globex", job_title="Designer", applied_at="2026-01-10")

    for stage, day in [("screening", "2026-01-08"), ("offer", "2026-01-12")]:
        response = client.post(
            f"/api/applications/{first['id']}/history",
            json={"stage": stage, "date": f"{day}T10:00:00"},
        )
        assert response.status_code == 201

    summary = client.get("/api/dashboard/summary")
    assert summary.status_code == 200, summary.text
    payload = summary.json()
    assert payload["total_applications"] == 2
    assert payload["total_offers"] == 1
    assert payload["response_rate"] == 50.0
    avg_days = {item["stage"]: item["avg_days"] for item in payload["avg_days_per_stage"]}
    assert avg_days["application"] == 3.4
    assert avg_days["screening"] == 4.0

    ranking = client.get("/api/dashboard/platform-ranking")
    assert ranking.status_code == 200, ranking.text
    rows = ranking.json()
    assert rows[0]["total"] == 2
    assert rows[0]["conversions"] == 1
    assert rows[0]["conversion_rate"] == 50.0

    heatmap = client.get("/api/dashboard/heatmap")
    assert heatmap.status_code == 200, heatmap.text
    assert heatmap.json() == [
        {"date": "2026-01-05", "count": 1},
        {"date": "2026-01-10", "count": 1},
    ]


def test_uploads_resolve_storage_from_backend_not_cwd(client: TestClient, tmp_path: Path, monkeypatch):
    import shutil
    import uuid

    from app.core.config import settings

    backend_dir = Path(__file__).resolve().parent.parent
    storage_name = f"test-storage-{uuid.uuid4().hex}"
    storage_dir = backend_dir / storage_name

    monkeypatch.setattr(settings, "STORAGE_DIR", storage_name)
    monkeypatch.chdir(tmp_path)
    try:
        upload = client.post(
            "/api/resumes/",
            data={"name": "My CV"},
            files={"file": ("cv.pdf", b"%PDF-1.4 test", "application/pdf")},
        )
        assert upload.status_code == 201, upload.text
        resume = upload.json()

        stored_files = [path for path in storage_dir.rglob("*") if path.is_file()]
        assert len(stored_files) == 1

        download = client.get(f"/api/resumes/{resume['id']}/download")
        assert download.status_code == 200, download.text
        assert download.content == b"%PDF-1.4 test"
    finally:
        shutil.rmtree(storage_dir, ignore_errors=True)


def test_absolute_storage_with_dotdot_still_serves_uploads(client: TestClient, tmp_path: Path, monkeypatch):
    import shutil

    from app.core.config import settings

    # Absolute path containing ".."; the canonical directory is tmp_path/storage.
    storage_dir = tmp_path / "nested" / ".." / "storage-absolute"
    canonical = (tmp_path / "storage-absolute").resolve()
    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))
    try:
        upload = client.post(
            "/api/resumes/",
            data={"name": "Absolute CV"},
            files={"file": ("cv.pdf", b"%PDF absolute", "application/pdf")},
        )
        assert upload.status_code == 201, upload.text
        resume = upload.json()
        assert any(path.is_file() for path in canonical.rglob("*"))

        download = client.get(f"/api/resumes/{resume['id']}/download")
        assert download.status_code == 200, download.text
        assert download.content == b"%PDF absolute"
    finally:
        shutil.rmtree(canonical, ignore_errors=True)


def test_migration_adds_work_mode_without_losing_rows(tmp_path: Path):
    """An existing database upgrades in place and keeps every application."""
    import subprocess
    import sys

    from alembic import command
    from alembic.config import Config

    backend_dir = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "existing.db"
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    config.attributes["db_url"] = f"sqlite:///{db_path}"

    command.upgrade(config, "add_profile_cert_courses")

    import sqlalchemy as sa

    engine = build_engine(f"sqlite:///{db_path}")
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO job_platform (id, name, registered_at, manual_resume, created_at, updated_at) "
                "VALUES (1, 'Direct', CURRENT_TIMESTAMP, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO application (id, platform_id, job_title, company, current_stage, status, applied_at, created_at, updated_at) "
                "VALUES (7, 1, 'Analista', 'Initech', 'interview', 'active', '2026-02-01', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO application_history (application_id, stage, date, created_at) "
                "VALUES (7, 'interview', '2026-02-02', CURRENT_TIMESTAMP)"
            )
        )

    config.attributes["db_url"] = f"sqlite:///{db_path}"
    command.upgrade(config, "head")

    with engine.connect() as connection:
        row = connection.execute(
            sa.text("SELECT job_title, company, current_stage, work_mode FROM application WHERE id = 7")
        ).one()
        assert row.job_title == "Analista"
        assert row.company == "Initech"
        assert row.current_stage == "interview"
        assert row.work_mode is None
        history = connection.execute(
            sa.text("SELECT stage FROM application_history WHERE application_id = 7")
        ).scalars().all()
        assert history == ["interview"]

    # The migration is what `jat init`/`alembic upgrade head` runs; a second
    # upgrade must be a no-op rather than an error.
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env={**__import__("os").environ, "DATABASE_URL": f"sqlite:///{db_path}"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_stage_configuration_rename_keeps_history_and_validates(client: TestClient):
    application = _create(client, current_stage="screening")
    added = client.post(
        f"/api/applications/{application['id']}/history",
        json={"stage": "interview", "date": "2026-01-10T10:00:00"},
    )
    assert added.status_code == 201

    stages = client.get("/api/meta/stages").json()
    screening = next(row for row in stages if row["name"] == "screening")
    renamed = client.patch(f"/api/meta/stages/{screening['id']}", json={"name": "triagem"})
    assert renamed.status_code == 200, renamed.text

    history = client.get(f"/api/applications/{application['id']}/history").json()
    assert [entry["stage"] for entry in history] == ["triagem", "interview"]
    assert client.get(f"/api/applications/{application['id']}").json()["current_stage"] == "interview"

    invalid_create = client.post(
        "/api/applications/",
        json={
            "platform_id": 1,
            "job_title": "X",
            "current_stage": "teleport",
            "status": "active",
            "applied_at": "2026-01-05",
        },
    )
    assert invalid_create.status_code == 400
    assert "must be one of" in invalid_create.json()["detail"]

    invalid_move = client.post(
        f"/api/applications/{application['id']}/history",
        json={"stage": "teleport", "date": "2026-01-11T10:00:00"},
    )
    assert invalid_move.status_code == 400

    # A stage that is still referenced cannot be deleted.
    delete_used = client.delete(f"/api/meta/stages/{screening['id']}")
    assert delete_used.status_code == 409

    custom = client.post("/api/meta/stages", json={"name": "team fit"}).json()
    reordered = client.put(
        "/api/meta/stages/order",
        json={"ids": [custom["id"]] + [row["id"] for row in stages]},
    )
    assert reordered.status_code == 200, reordered.text
    assert reordered.json()[0]["name"] == "team fit"
    deleted = client.delete(f"/api/meta/stages/{custom['id']}")
    assert deleted.status_code == 204


def test_appointments_reject_end_before_start(client: TestClient):
    invalid = client.post(
        "/api/appointments/",
        json={
            "title": "Interview",
            "type": "interview",
            "starts_at": "2026-12-20T11:00:00",
            "ends_at": "2026-12-20T10:00:00",
        },
    )
    assert invalid.status_code == 422

    created = client.post(
        "/api/appointments/",
        json={
            "title": "Interview",
            "type": "interview",
            "starts_at": "2026-12-20T10:00:00",
            "ends_at": "2026-12-20T11:00:00",
        },
    ).json()
    moved = client.patch(
        f"/api/appointments/{created['id']}", json={"starts_at": "2026-12-20T12:00:00"}
    )
    assert moved.status_code == 400
    assert "later than starts_at" in moved.json()["detail"]


def test_saved_jobs_are_pre_application(client: TestClient):
    _create(client, company="Later", status="saved")
    _create(client, company="Applied", status="active")

    summary = client.get("/api/dashboard/summary").json()
    assert summary["total_applications"] == 1
    assert summary["total_saved"] == 1

    saved = client.get("/api/applications/", params={"status": "saved"}).json()
    assert [row["company"] for row in saved] == ["Later"]

    distribution = client.get("/api/dashboard/status-distribution").json()
    assert {row["stage"] for row in distribution} == {"application"}

    invalid_status = client.get("/api/applications/", params={"status": "ghost"})
    assert invalid_status.status_code == 400
