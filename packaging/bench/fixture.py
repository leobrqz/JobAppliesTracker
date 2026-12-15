#!/usr/bin/env python3
"""Generate disposable synthetic JobTracker profiles for benchmarks.

Usage:
    backend/.venv/Scripts/python.exe packaging/bench/fixture.py --profile empty --out DIR
    backend/.venv/Scripts/python.exe packaging/bench/fixture.py --profile voluminous --out DIR

The fixture is deterministic (fixed seed and anchor date) and contains only
fictional data. It never touches the repository database or a real profile.
"""

from __future__ import annotations

import argparse
import os
import random
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
ANCHOR = datetime(2026, 12, 14, 9, 0, 0)


def log(message: str) -> None:
    print(f"[fixture] {message}", flush=True)


def run_init(env: dict[str, str]) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "app.cli", "init"],
        cwd=str(BACKEND),
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit("fixture init failed:\n" + result.stdout[-1500:] + result.stderr[-2500:])


def seed_voluminous(env: dict[str, str], out: Path) -> dict:
    # Import after env is set: app.core.config reads DATABASE_URL/STORAGE_DIR at import.
    for key, value in env.items():
        os.environ[key] = value
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    from app.core.database import SessionLocal  # noqa: E402
    from app.models.action import Action, ActionChecklistItem  # noqa: E402
    from app.models.application import Application  # noqa: E402
    from app.models.application_history import ApplicationHistory  # noqa: E402
    from app.models.appointment import Appointment  # noqa: E402
    from app.models.assistant import Memory  # noqa: E402
    from app.models.company import Company  # noqa: E402
    from app.models.contact import Contact  # noqa: E402
    from app.models.interview import InterviewAnswer, InterviewQuestion, InterviewSession  # noqa: E402
    from app.models.job_platform import JobPlatform  # noqa: E402
    from app.models.profile_about_me import ProfileAboutMe  # noqa: E402
    from app.models.profile_certification import CertificationEntry  # noqa: E402
    from app.models.profile_course import CourseEntry  # noqa: E402
    from app.models.profile_data import ProfileData  # noqa: E402
    from app.models.profile_education import EducationEntry, EducationHighlight  # noqa: E402
    from app.models.profile_experience import ExperienceBullet, ExperienceEntry  # noqa: E402
    from app.models.profile_project import ProjectBullet, ProjectEntry  # noqa: E402
    from app.models.profile_skill import SkillGroup, SkillItem  # noqa: E402
    from app.models.resume import Resume  # noqa: E402

    rng = random.Random(102026)
    db = SessionLocal()
    storage = Path(env["STORAGE_DIR"])
    (storage / "resumes").mkdir(parents=True, exist_ok=True)

    platforms = db.query(JobPlatform).order_by(JobPlatform.id).all()
    if not platforms:
        raise SystemExit("default platforms were not seeded")

    # Resumes (small synthetic text files stored through the storage layout).
    resumes = []
    for idx in range(3):
        filename = f"fixture-resume-{idx + 1}.txt"
        path = storage / "resumes" / filename
        path.write_text(
            f"Synthetic Candidate {idx + 1}\nSenior Software Engineer\nPython, SQL, TypeScript, React, FastAPI, SQLite\n"
            + ("Built reliable distributed services and mentored engineers.\n" * 8),
            encoding="utf-8",
        )
        resumes.append(Resume(name=f"Fixture Resume {idx + 1}", file_path=f"resumes/{filename}",
                              description=f"Synthetic resume variant {idx + 1}"))
    db.add_all(resumes)
    db.flush()

    prefix = ["Nimbus", "Aurora", "Cobalt", "Vertex", "Lumen", "Orbit", "Harbor", "Quartz", "Fable", "Kestrel",
              "Juniper", "Solstice", "Pioneer", "Atlas", "Beacon", "Cinder", "Delta", "Echo", "Forge", "Grove"]
    suffix = ["Labs", "Systems", "Analytics", "Health", "Logistics", "Robotics", "Fintech", "Cloud", "Studio", "Works"]
    companies = []
    for i in range(120):
        name = f"{prefix[i % len(prefix)]} {suffix[(i // len(prefix)) % len(suffix)]} {i + 1:03d}"
        companies.append(Company(
            name=name,
            website=f"https://company{i + 1}.example.invalid",
            notes=f"Synthetic company record {i + 1}. Remote-friendly fictional employer.",
        ))
    db.add_all(companies)
    db.flush()

    titles = ["Backend Engineer", "Senior Python Developer", "Full Stack Engineer", "Platform Engineer",
              "Data Engineer", "Frontend Engineer", "Site Reliability Engineer", "Machine Learning Engineer",
              "DevOps Engineer", "Software Engineer II", "Staff Engineer", "Engineering Manager"]
    techs = ["Python", "FastAPI", "SQLAlchemy", "SQLite", "PostgreSQL", "React", "TypeScript", "Docker",
             "Kubernetes", "AWS", "Linux", "GraphQL", "REST APIs", "CI/CD", "pytest", "Redis"]
    modes = ["remote", "hybrid", "onsite"]
    seniorities = ["Junior", "Pleno", "Senior", "Staff", "Lead"]
    contract_types = ["CLT", "PJ", "Full-time", "Contract"]
    stages_order = ["application", "screening", "interview", "assessment", "offer", "closed"]

    status_plan = (
        ["saved"] * 80
        + ["active"] * 650
        + ["in_progress"] * 250
        + ["rejected"] * 300
        + ["offered"] * 40
        + ["closed"] * 130
    )
    rng.shuffle(status_plan)
    total_apps = len(status_plan)
    applications = []
    histories: list[ApplicationHistory] = []
    app_meta: list[tuple[Application, list[str]]] = []
    for i, status in enumerate(status_plan):
        applied = ANCHOR - timedelta(days=rng.randint(0, 210), hours=rng.randint(0, 12))
        if status == "saved":
            applied = ANCHOR - timedelta(days=rng.randint(0, 14), hours=rng.randint(0, 10))
            stage = "application"
            hist_stages = ["application"]
        elif status == "active":
            stage = rng.choice(["application", "application", "screening"])
            hist_stages = ["application"] + (["screening"] if stage == "screening" else [])
        elif status == "in_progress":
            stage = rng.choice(["screening", "interview", "assessment"])
            hist_stages = ["application", "screening"]
            if stage in ("interview", "assessment"):
                hist_stages.append(stage)
        elif status == "offered":
            stage = "offer"
            hist_stages = ["application", "screening", "interview", "offer"]
        elif status == "rejected":
            stage = "closed"
            hist_stages = ["application"] + rng.choice([["screening"], ["screening", "interview"], ["screening", "interview", "assessment"]]) + ["closed"]
        else:
            stage = "closed"
            hist_stages = ["application"] + rng.choice([[], ["screening"], ["screening", "interview"]]) + ["closed"]
        title = rng.choice(titles)
        company = companies[i % len(companies)]
        desc_techs = rng.sample(techs, k=5)
        description = (
            f"We are hiring a {title} at {company.name}. You will build reliable services with "
            + ", ".join(desc_techs)
            + ". Responsibilities include designing APIs, reviewing code, improving observability and collaborating "
              "with product teams. Requirements: 3+ years of experience, strong communication, SQL, testing and "
              "continuous delivery. This is a fictional posting generated for local performance testing. "
            + ("Additional context about the role and team. " * rng.randint(2, 5))
        )
        app = Application(
            platform_id=rng.choice(platforms).id,
            job_title=f"{title} {i + 1}",
            company=company.name,
            company_id=company.id,
            salary=Decimal(rng.randint(4000, 22000)) if rng.random() < 0.7 else None,
            salary_currency="BRL" if rng.random() < 0.7 else None,
            pay_period="monthly" if rng.random() < 0.6 else "annual",
            seniority=rng.choice(seniorities),
            contract_type=rng.choice(contract_types),
            work_mode=rng.choice(modes),
            application_url=f"https://jobs.example.invalid/role/{i + 1}",
            job_description=description,
            current_stage=stage,
            status=status,
            applied_at=applied,
            resume_id=resumes[i % len(resumes)].id if status != "saved" else None,
            archived_at=ANCHOR - timedelta(days=rng.randint(1, 20)) if (i % 17 == 0 and status in ("rejected", "closed", "active")) else None,
        )
        if app.salary_currency is None:
            app.pay_period = None
        applications.append(app)
        app_meta.append((app, hist_stages))

    db.add_all(applications)
    db.flush()

    for app, hist_stages in app_meta:
        cursor = app.applied_at
        for idx, stage_name in enumerate(hist_stages):
            if idx > 0:
                cursor = cursor + timedelta(days=rng.randint(1, 14), hours=rng.randint(1, 8))
                if cursor > ANCHOR:
                    cursor = ANCHOR - timedelta(hours=rng.randint(1, 48))
            histories.append(ApplicationHistory(
                application_id=app.id,
                stage=stage_name,
                date=cursor,
                notes=f"Synthetic stage transition to {stage_name}" if idx else "Synthetic initial application",
            ))
    db.add_all(histories)

    # Actions and checklists
    actions = []
    for i in range(750):
        app = applications[i % total_apps]
        is_open = i < 520
        due = ANCHOR + timedelta(days=rng.randint(-12, 25), hours=rng.randint(0, 8)) if is_open else ANCHOR - timedelta(days=rng.randint(1, 90))
        actions.append(Action(
            application_id=app.id,
            title=f"{'Follow up' if i % 2 else 'Send update'} on {app.job_title}",
            description="Synthetic reminder task for performance testing.",
            status="open" if is_open else "done",
            priority=rng.choice(["low", "medium", "high"]),
            due_at=due,
            remind_at=due - timedelta(hours=2) if is_open and i % 3 == 0 else None,
            completed_at=None if is_open else due - timedelta(days=1),
        ))
    db.add_all(actions)
    db.flush()
    checklist = []
    for i, action in enumerate(actions[:360]):
        for pos in range(2 + i % 3):
            checklist.append(ActionChecklistItem(
                action_id=action.id,
                label=f"Step {pos + 1}",
                done=(not action.status == "open") or pos == 0,
                position=pos,
            ))
    db.add_all(checklist)

    # Appointments
    appointments = []
    types = ["interview", "follow_up", "recruiter_call", "assessment"]
    for i in range(350):
        app = applications[(i * 3) % total_apps]
        start = ANCHOR + timedelta(days=rng.randint(-70, 35), hours=rng.randint(-2, 8))
        appointments.append(Appointment(
            application_id=app.id,
            title=f"{rng.choice(['Technical interview', 'Recruiter screen', 'Hiring manager call', 'Follow-up'])} - {app.company}",
            type=rng.choice(types),
            platform=rng.choice(["Google Meet", "Teams", "Zoom", "Phone"]),
            meeting_url="https://meet.example.invalid/abc" if i % 2 == 0 else None,
            starts_at=start,
            ends_at=start + timedelta(minutes=45),
            notes="Synthetic appointment.",
        ))
    db.add_all(appointments)

    # Contacts
    first = ["Ana", "Bruno", "Carla", "Diego", "Elena", "Felipe", "Gabriela", "Hugo", "Iris", "Joao"]
    last = ["Silva", "Souza", "Lima", "Costa", "Rocha", "Almeida", "Nunes", "Pires", "Moraes", "Rocha"]
    contacts = []
    for i in range(500):
        app = applications[(i * 7) % total_apps]
        name = f"{first[i % len(first)]} {last[(i // 10) % len(last)]} {i + 1}"
        contacts.append(Contact(
            application_id=app.id,
            name=name,
            role=rng.choice(["Recruiter", "Engineering Manager", "Talent Partner", "Tech Lead"]),
            email=f"contact{i + 1}@example.invalid",
            phone=f"+55 11 5550-{i:04d}",
            linkedin_url=f"https://linkedin.example.invalid/in/contact-{i + 1}",
            notes="Fictional contact for testing.",
        ))
    db.add_all(contacts)

    # Profile sections
    db.add(ProfileAboutMe(description="Synthetic senior software engineer profile used for local benchmarks. " * 4))
    experiences = []
    for i in range(8):
        experiences.append(ExperienceEntry(
            job_title=rng.choice(["Backend Engineer", "Software Engineer", "Tech Lead", "Platform Engineer"]),
            company=f"Synthetic Employer {i + 1}",
            start_date=date(2015 + i, 1 + (i % 6), 1),
            end_date=None if i == 0 else date(2016 + i, 12, 1),
            is_current=(i == 0),
            seniority=rng.choice(["Pleno", "Senior", "Lead"]),
            summary="Synthetic experience summary with measurable outcomes.",
            display_order=i,
        ))
    db.add_all(experiences)
    db.flush()
    bullets = []
    for exp in experiences:
        for pos in range(4):
            bullets.append(ExperienceBullet(
                experience_entry_id=exp.id,
                content=f"Delivered service improvement number {pos + 1} reducing latency and improving reliability.",
                display_order=pos,
            ))
    db.add_all(bullets)

    education = []
    for i in range(4):
        education.append(EducationEntry(
            institution=f"Synthetic University {i + 1}", degree=rng.choice(["BSc Computer Science", "MSc Software Engineering"]),
            field_of_study="Computer Science", start_date=date(2008 + i, 2, 1), end_date=date(2011 + i, 12, 1),
            is_current=False, description="Synthetic education description.", display_order=i,
        ))
    db.add_all(education)
    db.flush()
    db.add_all([EducationHighlight(education_entry_id=e.id, content=f"Honors project {j + 1}", display_order=j)
                for e in education for j in range(2)])

    projects = []
    for i in range(6):
        projects.append(ProjectEntry(
            name=f"Synthetic Project {i + 1}", role="Maintainer", url="https://project.example.invalid",
            repository_url="https://code.example.invalid/project", start_date=date(2020, 1, 1), end_date=date(2022, 1, 1),
            is_current=False, description="Synthetic side project.", display_order=i,
        ))
    db.add_all(projects)
    db.flush()
    db.add_all([ProjectBullet(project_entry_id=p.id, content=f"Implemented component {j + 1}", display_order=j)
                for p in projects for j in range(3)])

    groups = []
    for i in range(8):
        groups.append(SkillGroup(name=f"Skill Group {i + 1}", description="Synthetic skills", display_order=i))
    db.add_all(groups)
    db.flush()
    db.add_all([SkillItem(skill_group_id=g.id, name=f"Skill {gi * 8 + si + 1}", level="Advanced", display_order=si)
                for gi, g in enumerate(groups) for si in range(6)])

    db.add_all([CertificationEntry(name=f"Certification {i + 1}", issuer="Synthetic Institute",
                                   issued_on=date(2019 + (i % 6), 1 + (i % 12), 10), display_order=i)
                for i in range(12)])
    db.add_all([CourseEntry(title=f"Course {i + 1}", provider="Synthetic Academy",
                            completed_on=date(2020 + (i % 6), 1 + (i % 12), 5), duration_hours=Decimal("12.5"),
                            display_order=i) for i in range(15)])
    db.add_all([ProfileData(label=f"Field {i + 1}", value=f"Synthetic profile value {i + 1}", type="text")
                for i in range(24)])
    db.add_all([Memory(text=f"Synthetic career memory note number {i + 1} with enough detail to search.", kind="fact",
                       scope="private", source="manual") for i in range(30)])

    # Interview practice history
    for i in range(20):
        session = InterviewSession(
            application_id=applications[i].id, role=applications[i].job_title, company=applications[i].company or "",
            kind=rng.choice(["technical", "behavioral", "mixed"]), mode="practice" if i % 2 == 0 else "actual",
            status="done" if i % 3 else "open",
        )
        db.add(session)
        db.flush()
        for q in range(5):
            question = InterviewQuestion(session_id=session.id, kind=rng.choice(["technical", "behavioral"]),
                                         topic="Python", question=f"Explain concept {q + 1} for this synthetic role.",
                                         guidance="Use a concrete example.", source="offline", display_order=q)
            db.add(question)
            db.flush()
            if i % 3 != 0 and q < 2:
                db.add(InterviewAnswer(question_id=question.id, answer="Synthetic practice answer.", feedback="Good structure.",
                                       score=4))

    db.commit()
    db.close()

    db_path = out / "jobappliestracker.db"
    summary = {
        "profile": "voluminous",
        "companies": len(companies),
        "applications": total_apps,
        "history_rows": len(histories),
        "actions": len(actions),
        "checklist_items": len(checklist),
        "appointments": len(appointments),
        "contacts": len(contacts),
    }
    log(f"seeded {summary}; db={db_path.stat().st_size / 1024:.0f} KiB")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=["empty", "voluminous"], required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    out = Path(args.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    storage = out / "storage"
    storage.mkdir(exist_ok=True)
    env = {
        **os.environ,
        "DATABASE_URL": "sqlite:///" + (out / "jobappliestracker.db").as_posix(),
        "STORAGE_DIR": str(storage),
        "JOBAPPLIES_DATA_DIR": str(out),
    }
    env.pop("CORS_ORIGINS", None)
    run_init(env)
    summary: dict = {"profile": args.profile}
    if args.profile == "voluminous":
        summary = seed_voluminous(env, out)
    log(f"fixture ready at {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
