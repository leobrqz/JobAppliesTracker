from datetime import datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401  ensure every existing table is registered
from app.core.database import Base, build_engine, get_db
from app.models import interview as interview_models  # noqa: F401
from app.models.application import Application
from app.models.job_platform import JobPlatform
from app.routes.interviews import router as interviews_router


@pytest.fixture()
def client(tmp_path: Path):
    engine = build_engine(f"sqlite:///{tmp_path / 'interviews.db'}")
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)

    with TestingSession() as db:
        platform = JobPlatform(name="Direct", registered_at=datetime(2026, 1, 1))
        db.add(platform)
        db.flush()
        db.add(Application(
            platform_id=platform.id, job_title="Backend Engineer", company="Acme",
            current_stage="interview", status="active", applied_at=datetime(2026, 1, 5),
            job_description="Build APIs with Python, FastAPI, SQL and Postgres.",
        ))
        db.commit()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(interviews_router)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def _create(client: TestClient, **overrides) -> dict:
    payload = {"kind": "technical", "mode": "practice", "application_id": 1}
    payload.update(overrides)
    response = client.post("/api/interviews/", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_create_session_snapshots_job_and_lists_in_workspace(client: TestClient):
    session = _create(client)
    assert session["role"] == "Backend Engineer"
    assert session["company"] == "Acme"
    assert session["kind"] == "technical"

    workspace = client.get("/api/interviews/").json()
    assert workspace["sessions"][0]["id"] == session["id"]
    assert {p["id"] for p in workspace["providers"]} >= {"offline"}
    assert [j["role"] for j in workspace["jobs"]] == ["Backend Engineer"]


def test_offline_questions_are_deterministic_and_topic_aware(client: TestClient):
    session = _create(client)
    generated = client.post(
        f"/api/interviews/{session['id']}/questions",
        json={"count": 4, "provider": "offline"},
    )
    assert generated.status_code == 200, generated.text
    questions = generated.json()["questions"]
    assert len(questions) == 4
    assert all(q["source"] == "offline" for q in questions)
    assert all(q["kind"] == "technical" for q in questions)
    topics = {q["topic"] for q in questions}
    assert topics & {"Python", "Backend & APIs", "Databases & SQL"}


@pytest.mark.parametrize("kind", ["technical", "behavioral", "mixed"])
def test_offline_questions_fill_eight_without_job_context(client: TestClient, kind: str):
    session = _create(client, kind=kind, application_id=None)
    generated = client.post(
        f"/api/interviews/{session['id']}/questions",
        json={"count": 8, "provider": "offline"},
    )
    assert generated.status_code == 200, generated.text
    questions = generated.json()["questions"]
    assert len(questions) == 8
    assert len({question["question"].casefold() for question in questions}) == 8
    assert all(question["guidance"] for question in questions)


def test_behavioral_questions_include_star_guidance(client: TestClient):
    session = _create(client, kind="behavioral")
    generated = client.post(
        f"/api/interviews/{session['id']}/questions",
        json={"count": 3, "provider": "offline"},
    ).json()
    assert all(q["kind"] == "behavioral" for q in generated["questions"])
    assert all("STAR" in (q["guidance"] or "") for q in generated["questions"])


def test_answer_feedback_is_persisted_with_score(client: TestClient):
    session = _create(client)
    question = client.post(
        f"/api/interviews/{session['id']}/questions",
        json={"count": 1, "provider": "offline"},
    ).json()["questions"][0]

    submitted = client.post(
        f"/api/interviews/{session['id']}/answer",
        json={"question_id": question["id"], "provider": "offline",
              "answer": "I built a rate-limited ingestion pipeline using FastAPI and "
                        "Postgres, cutting sync time from 40 minutes to 9 minutes."},
    )
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()["answer"]
    assert result["answer"].startswith("I built")
    assert result["feedback"]
    assert 1 <= result["score"] <= 5

    detail = client.get(f"/api/interviews/{session['id']}").json()
    persisted = next(q for q in detail["questions"] if q["id"] == question["id"])
    assert persisted["answer"]["score"] == result["score"]


def test_log_question_records_actual_history(client: TestClient):
    session = _create(client, mode="actual", kind="mixed")
    logged = client.post(
        f"/api/interviews/{session['id']}/log",
        json={"kind": "technical", "topic": "SQL", "question": "Explain joins",
              "answer": "Inner joins keep matching rows only.", "score": 4},
    )
    assert logged.status_code == 200, logged.text
    assert logged.json()["source"] == "manual"

    history = client.get("/api/interviews/history").json()
    assert any(row["question"] == "Explain joins" for row in history)
    assert history[0]["mode"] == "actual"


def test_history_filters_by_job(client: TestClient):
    _create(client)
    other = client.post("/api/interviews/", json={"kind": "technical"}).json()
    client.post(f"/api/interviews/{other['id']}/log",
                json={"question": "Unlinked question"})

    assert len(client.get("/api/interviews/history", params={"job_id": 1}).json()) == 0
    assert len(client.get("/api/interviews/history").json()) == 1


def test_star_salary_and_followup_work_offline(client: TestClient):
    star = client.post("/api/interviews/prepare",
                       json={"question": "Tell me about a time you failed",
                             "provider": "offline"}).json()
    assert star["source"] == "offline"
    assert star["answer"]

    salary = client.post("/api/interviews/salary",
                         json={"application_id": 1, "offer": "90k",
                               "provider": "offline"}).json()
    assert salary["role"] == "Backend Engineer"
    assert salary["script"]

    followup = client.post("/api/interviews/followup",
                           json={"application_id": 1, "kind": "thank_you",
                                 "provider": "offline"}).json()
    assert followup["subject"]
    assert "Best regards" in followup["body"]


def test_delete_session_cascades_to_questions(client: TestClient):
    session = _create(client)
    client.post(f"/api/interviews/{session['id']}/questions",
                json={"count": 2, "provider": "offline"})
    assert client.delete(f"/api/interviews/{session['id']}").status_code == 200
    assert client.get(f"/api/interviews/{session['id']}").status_code == 404
    assert len(client.get("/api/interviews/history").json()) == 0


def test_unknown_provider_falls_back_to_offline(client: TestClient):
    session = _create(client)
    generated = client.post(
        f"/api/interviews/{session['id']}/questions",
        json={"count": 2, "provider": "openai"},
    )
    # No credentials in this environment, so the deterministic bank is used.
    assert generated.status_code == 200, generated.text
    assert all(q["source"] == "offline" for q in generated.json()["questions"])
