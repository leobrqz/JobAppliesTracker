from datetime import date, datetime
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401  (register every table on Base.metadata)
from app.core.database import Base, build_engine, get_db
from app.models.application import Application
from app.models.application_history import ApplicationHistory
from app.models.job_platform import JobPlatform
from app.models.profile_about_me import ProfileAboutMe
from app.models.profile_data import ProfileData
from app.models.profile_experience import ExperienceEntry
from app.models.profile_skill import SkillGroup, SkillItem
from app.models.resume import Resume
from app.routes.insights import router as insights_router
from app.services import insights as insights_service


@pytest.fixture()
def db(tmp_path: Path):
    engine = build_engine(f"sqlite:///{tmp_path / 'insights.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()
    yield session
    session.close()
    engine.dispose()


def _platform(db, pid: int, name: str) -> None:
    db.add(JobPlatform(id=pid, name=name, registered_at=datetime(2026, 1, 1)))


def _resume(db, rid: int, name: str) -> None:
    db.add(Resume(id=rid, name=name, file_path=f"resumes/{rid}.pdf"))


def _app(db, **kwargs) -> Application:
    defaults = dict(
        platform_id=1,
        job_title="Backend Developer",
        company="Acme",
        status="active",
        current_stage="application",
        applied_at=datetime(2026, 1, 5),
    )
    defaults.update(kwargs)
    app = Application(**defaults)
    db.add(app)
    return app


def _history(db, app_id: int, stage: str, when: datetime) -> None:
    db.add(ApplicationHistory(application_id=app_id, stage=stage, date=when))


def _seed_pipeline(db) -> None:
    """Three pipeline applications plus a saved job, with history and tech."""
    _platform(db, 1, "LinkedIn")
    _platform(db, 2, "Direct")
    _resume(db, 1, "Backend v3")
    _resume(db, 2, "Generalist")

    a1 = _app(
        db,
        platform_id=1,
        resume_id=1,
        job_title="Senior Backend Engineer",
        seniority="Senior",
        job_description="Python FastAPI Docker AWS",
        applied_at=datetime(2026, 1, 5),
    )
    a2 = _app(
        db,
        platform_id=1,
        resume_id=2,
        job_title="Frontend Developer",
        seniority="Junior",
        job_description="React TypeScript",
        applied_at=datetime(2026, 1, 6),
    )
    a3 = _app(
        db,
        platform_id=2,
        resume_id=1,
        job_title="Platform Engineer",
        seniority="Senior",
        status="offered",
        current_stage="offer",
        job_description="Python Kubernetes",
        applied_at=datetime(2026, 1, 7),
    )
    _app(
        db,
        platform_id=1,
        status="saved",
        current_stage="application",
        job_title="Saved ML role",
        job_description="Python Docker Kubernetes AWS",
        applied_at=datetime(2026, 1, 8),
    )
    db.flush()

    _history(db, a1.id, "application", datetime(2026, 1, 5, 10))
    _history(db, a1.id, "screening", datetime(2026, 1, 8, 10))
    _history(db, a1.id, "interview", datetime(2026, 1, 12, 10))
    _history(db, a2.id, "application", datetime(2026, 1, 6, 10))
    _history(db, a3.id, "application", datetime(2026, 1, 7, 10))
    _history(db, a3.id, "offer", datetime(2026, 1, 9, 10))
    db.commit()


def test_overview_metrics_and_sample_sizes(db) -> None:
    _seed_pipeline(db)
    result = insights_service.overview(db)

    summary = result["summary"]
    assert summary["total_applications"] == 3
    assert summary["sample_size"] == 3
    assert summary["total_saved"] == 1
    assert summary["responses"] == 2
    assert summary["response_rate"] == 66.7
    assert summary["interviews"] == 2
    assert summary["interview_rate"] == 66.7
    assert summary["offers"] == 1
    assert summary["offer_rate"] == 33.3
    assert summary["rejections"] == 0
    assert summary["avg_days_to_response"] == 2.5

    # Resume cohorts carry both the CV and the version comparison.
    by_resume = {row["name"]: row for row in result["by_resume"]}
    assert by_resume["Backend v3"]["applications"] == 2
    assert by_resume["Backend v3"]["responses"] == 2
    assert by_resume["Backend v3"]["interviews"] == 2
    assert by_resume["Backend v3"]["offers"] == 1
    assert by_resume["Generalist"]["applications"] == 1
    assert by_resume["Generalist"]["responses"] == 0

    by_platform = {row["name"]: row for row in result["by_platform"]}
    assert by_platform["LinkedIn"]["applications"] == 2
    assert by_platform["Direct"]["applications"] == 1
    assert by_platform["Direct"]["offer_rate"] == 100.0

    by_seniority = {row["seniority"]: row for row in result["by_seniority"]}
    assert by_seniority["Senior"]["applications"] == 2
    assert by_seniority["Junior"]["applications"] == 1

    by_tech = {row["technology"]: row for row in result["by_technology"]}
    assert by_tech["python"]["applications"] == 2
    assert by_tech["react"]["applications"] == 1

    # Stage duration uses the real transitions and reports sample sizes.
    durations = {row["stage"]: row for row in result["stage_duration"]}
    assert durations["application"]["avg_days"] == 2.5
    assert durations["application"]["sample_size"] == 2
    assert durations["screening"]["avg_days"] == 4.0

    # Skills demand is derived from the saved (wish-list) job.
    demand = {row["skill"]: row for row in result["skills_demand"]}
    assert demand["python"]["postings"] == 1

    # Filter options expose the universe for the UI dropdowns.
    assert {row["name"] for row in result["filters"]["resumes"]} == {"Backend v3", "Generalist"}
    assert result["filters"]["resumes_without"] == 0


def test_overview_filters_by_dimension(db) -> None:
    _seed_pipeline(db)
    by_resume = insights_service.overview(db, resume_id=1)["summary"]
    assert by_resume["total_applications"] == 2
    assert by_resume["offers"] == 1

    by_tech = insights_service.overview(db, technology="react")["summary"]
    assert by_tech["total_applications"] == 1

    by_platform = insights_service.overview(db, platform_id=2)["summary"]
    assert by_platform["total_applications"] == 1
    assert by_platform["offer_rate"] == 100.0

    by_status = insights_service.overview(db, status="offered")["summary"]
    assert by_status["total_applications"] == 1


def _seed_profile(db) -> None:
    db.add(ProfileData(label="Full Name", value="Ada Lovelace", type="text"))
    db.add(ProfileData(label="work mode", value="remote", type="preference"))
    db.add(ProfileData(label="salary expectation", value="90000", type="preference"))
    db.add(ProfileAboutMe(id=1, description="Senior backend engineer."))

    group = SkillGroup(id=1, name="Backend", display_order=0)
    db.add(group)
    db.flush()
    for order, name in enumerate(("Python", "FastAPI", "Docker")):
        db.add(SkillItem(skill_group_id=group.id, name=name, display_order=order))

    db.add(
        ExperienceEntry(
            id=1,
            job_title="Backend Engineer",
            company="Globex",
            start_date=date(2018, 1, 1),
            end_date=None,
            is_current=True,
            seniority="Senior",
            display_order=0,
        )
    )
    db.commit()


def test_match_job_returns_dimensioned_report(db) -> None:
    _platform(db, 1, "LinkedIn")
    job = _app(
        db,
        platform_id=1,
        job_title="Senior Python Engineer",
        seniority="Senior",
        work_mode="remote",
        salary=100000,
        salary_currency="USD",
        pay_period="annual",
        job_description="We need a senior Python developer with 5+ years of experience "
        "in Docker and Kubernetes. Remote work.",
    )
    db.flush()
    _seed_profile(db)

    report = insights_service.match_job(db, job.id)
    assert report["job"]["job_title"] == "Senior Python Engineer"
    assert report["job"]["platform"] == "LinkedIn"

    dimensions = {dim["key"]: dim for dim in report["dimensions"]}
    assert set(dimensions) == {"technical", "experience", "seniority", "preferences", "coverage"}

    assert dimensions["technical"]["score"] > 0
    assert dimensions["experience"]["score"] == 100
    assert dimensions["seniority"]["score"] == 100
    # A matching work mode produces a non-null preference score.
    assert dimensions["preferences"]["score"] is not None
    assert dimensions["preferences"]["score"] == 100
    assert report["job"]["salary"] == "Listed"
    serialized = json.dumps(report)
    assert "90000" not in serialized
    assert "100000" not in serialized
    assert "USD" not in serialized
    assert "annual" not in serialized
    assert isinstance(report["overall_score"], int)

    # The technical dimension explains which skills matched and which are gaps.
    tech = dimensions["technical"]
    assert "python" in [item["label"].casefold() for item in tech["evidence"]]
    assert "kubernetes" in [item["label"].casefold() for item in tech["gaps"]]
    assert isinstance(report["missing_data"], list)

    # The range comparison still affects the score without returning either amount.
    job.salary = 50000
    db.flush()
    below_expectation = insights_service.match_job(db, job.id)
    below_preferences = next(
        dim for dim in below_expectation["dimensions"] if dim["key"] == "preferences"
    )
    assert below_preferences["score"] == 50
    assert "50000" not in json.dumps(below_expectation)


def test_match_job_handles_missing_resume_and_job(db) -> None:
    _platform(db, 1, "LinkedIn")
    job = _app(db, job_title="Any role", job_description="Python Docker")
    db.flush()
    _seed_profile(db)

    # A resume id that does not exist returns 404.
    with pytest.raises(Exception) as error:
        insights_service.match_job(db, job.id, resume_id=9999)
    assert error.value.status_code == 404

    # A resume whose file is missing falls back to the profile, flagged.
    _resume(db, 9, "Ghost CV")
    db.commit()
    report = insights_service.match_job(db, job.id, resume_id=9)
    assert report["resume"]["name"] == "Ghost CV"
    assert report["resume"]["used_profile_fallback"] is True

    with pytest.raises(Exception) as missing:
        insights_service.match_job(db, 12345)
    assert missing.value.status_code == 404


def test_compare_jobs_ranks_saved_jobs(db) -> None:
    _platform(db, 1, "LinkedIn")
    good = _app(
        db,
        status="saved",
        current_stage="application",
        job_title="Senior Python Role",
        seniority="Senior",
        job_description="Python FastAPI Docker with 5 years experience",
    )
    for index in range(6):
        _app(
            db,
            status="saved",
            current_stage="application",
            job_title=f"Frontend React Role {index}",
            seniority="Senior",
            job_description="React Native Swift iOS mobile",
        )
    db.flush()
    _seed_profile(db)

    ranking = insights_service.compare_jobs(db, limit=2)
    assert ranking["count"] == 7
    assert len(ranking["jobs"]) == 2
    scores = [row["overall_score"] for row in ranking["jobs"]]
    assert scores == sorted(scores, reverse=True)
    assert ranking["jobs"][0]["id"] == good.id


def test_insights_router_is_exposed(db) -> None:
    _seed_pipeline(db)

    app = FastAPI()
    app.include_router(insights_router)

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    overview = client.get("/api/insights/overview")
    assert overview.status_code == 200, overview.text
    assert overview.json()["summary"]["total_applications"] == 3

    ranking = client.get("/api/insights/jobs/ranking")
    assert ranking.status_code == 200, ranking.text

    invalid = client.get("/api/insights/jobs/0/match")
    assert invalid.status_code == 422
