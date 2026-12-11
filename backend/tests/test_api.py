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

    assert normalize_database_url("job.db") == "sqlite:///job.db"
    assert normalize_database_url("sqlite:///job.db") == "sqlite:///job.db"
    with pytest.raises(ValueError):
        normalize_database_url("postgresql://user:pass@localhost/jobtracker")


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
