"""Application intelligence and multidimensional job matching.

Everything here is computed locally from the SQLite database, the profile and
an optional resume file. No model or network call is involved, so results are
deterministic, private and explainable.

Public entry points
-------------------
``overview(db, **filters)``   Full, JSON-serializable pipeline metrics with
                              sample sizes and the values available for each
                              filter.
``match_job(db, job_id, resume_id=None)``
                              A transparent, per-dimension match report for a
                              single job.
``compare_jobs(db, resume_id=None)``
                              A ranking of saved jobs across the same five
                              dimensions, so the UI can re-sort by any one of
                              them.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from functools import lru_cache
import os
import re
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from app.core.constants import STATUSES
from app.core.storage import get_file_path
from app.models.application import Application
from app.models.application_history import ApplicationHistory
from app.models.job_platform import JobPlatform
from app.models.profile_about_me import ProfileAboutMe
from app.models.profile_data import ProfileData
from app.models.profile_experience import ExperienceEntry
from app.models.profile_skill import SkillGroup
from app.models.resume import Resume
from app.services.resume_analysis import (
    ALIASES,
    analyze,
    concept,
    evidence,
    extract,
    fold,
)
from app.services.resume_draft import profile_text
from app.services.stage import list_stages

# --- Shared constants ------------------------------------------------------

# Statuses that prove the company replied even without a second history row.
TERMINAL_STATUSES = ("rejected", "offered", "closed")
UNKNOWN = "Unknown"
UNKNOWN_SENTINEL = "__unknown__"
# Dimensions, in the order they are presented and with their relative weight.
DIMENSIONS = (
    ("technical", "Technical compatibility", 30),
    ("experience", "Experience", 20),
    ("seniority", "Seniority", 15),
    ("preferences", "Personal preferences", 10),
    ("coverage", "CV coverage", 25),
)
_KNOWN_CONCEPTS = set(ALIASES.values())
_KNOWN_CONCEPTS.discard("")  # defensive

SENIORITY_RANK = {
    "principal engineer": 6, "principal": 6, "engineering manager": 6,
    "manager": 6, "head of": 6, "director": 6, "vp": 6, "c-level": 6,
    "c level": 6, "cto": 6, "ceo": 6, "staff": 5,
    "tech lead": 4, "team lead": 4, "techlead": 4, "lead": 4,
    "senior": 3, "sênior": 3, "sr": 3,
    "pleno": 2, "mid-level": 2, "mid level": 2, "middle": 2, "mid": 2, "pl": 2,
    "junior": 1, "júnior": 1, "jr": 1,
    "internship": 0, "intern": 0, "estagio": 0, "estágio": 0, "trainee": 0,
}


# --- Small pure helpers ----------------------------------------------------

def _rate(part: float, whole: int) -> float:
    return round(part / whole * 100, 1) if whole else 0.0


def _seniority_rank(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    normalized = fold(value).strip()
    if not normalized:
        return None
    for key in sorted(SENIORITY_RANK, key=len, reverse=True):
        if normalized == key or key in normalized:
            return SENIORITY_RANK[key]
    return None


def _seniority_label(value: Optional[str]) -> str:
    if not value or not str(value).strip():
        return UNKNOWN
    return str(value).strip()


_YEARS_RE = re.compile(
    r"(\d{1,2})\s*(?:\+)?\s*(?:anos?|years?|yrs?)(?:\s+de\s+experi[êe]ncia)?",
    re.IGNORECASE,
)


def _required_years(text: str) -> Optional[int]:
    numbers = [int(n) for n in _YEARS_RE.findall(text or "") if int(n) <= 30]
    return max(numbers) if numbers else None


@lru_cache(maxsize=4096)
def _tech_concepts(text: str) -> tuple[str, ...]:
    result: list[str] = []
    for term in extract(text):
        key = concept(term.label)
        if key in _KNOWN_CONCEPTS and key not in result:
            result.append(key)
    return tuple(result)


def _extract_techs(text: str, terms=None) -> list[str]:
    """Return the ordered, de-duplicated *known* concepts mentioned in a text."""
    if not text:
        return []
    if terms is None:
        return list(_tech_concepts(text))
    result: list[str] = []
    for term in terms:
        key = concept(term.label)
        if key in _KNOWN_CONCEPTS and key not in result:
            result.append(key)
    return result


def _techs_with_cache(text: str, cache: dict) -> list[str]:
    if not text:
        return []
    cached = cache.get(text)
    if cached is None:
        cached = _extract_techs(text)
        cache[text] = cached
    return cached


def _interview_rank(stages) -> int:
    for index, stage in enumerate(stages):
        name = fold(stage.name)
        if any(k in name for k in ("interview", "entrevista", "assessment", "avaliação", "offer", "oferta")):
            return index
    return min(2, len(stages) - 1) if stages else 0


def _stage_is_interview(name: str, rank_map: dict, interview_rank: int) -> bool:
    normalized = fold(name)
    position = rank_map.get(normalized)
    if position is not None:
        return position >= interview_rank
    return any(k in normalized for k in ("interview", "entrevista", "assessment", "avaliação", "offer", "oferta", "final"))


# --- Pipeline statistics ---------------------------------------------------

def _pipeline_query(db: Session):
    return db.query(Application).filter(
        Application.archived_at.is_(None),
        Application.status != "saved",
    )


def _compute_application_stats(db: Session, apps: list[Application], stages, tech_cache: dict | None = None) -> list[dict]:
    """Attach responded/interviewed flags, timings and technologies to each app."""
    rank_map = {fold(stage.name): index for index, stage in enumerate(stages)}
    interview_rank = _interview_rank(stages)
    app_ids = [app.id for app in apps]

    by_app: dict[int, list] = defaultdict(list)
    if app_ids:
        rows = (
            db.query(
                ApplicationHistory.application_id,
                ApplicationHistory.stage,
                ApplicationHistory.date,
            )
            .filter(ApplicationHistory.application_id.in_(app_ids))
            .order_by(ApplicationHistory.application_id, ApplicationHistory.date)
            .all()
        )
        for row in rows:
            by_app[row.application_id].append((row.date, row.stage))

    stats: list[dict] = []
    for app in apps:
        entries = sorted(by_app.get(app.id, []), key=lambda item: item[0])
        stage_names = [stage for _date, stage in entries] or [app.current_stage]
        distinct = set(stage_names)
        responded = len(distinct) > 1 or app.status in TERMINAL_STATUSES
        interviewed = app.status == "offered" or any(
            _stage_is_interview(name, rank_map, interview_rank) for name in stage_names
        )

        first_response_days = None
        if responded and len(entries) > 1:
            days = (entries[1][0] - entries[0][0]).total_seconds() / 86400
            if days >= 0:
                first_response_days = days

        transitions: list[tuple[str, float]] = []
        for (first_date, first_stage), (second_date, _second_stage) in zip(entries, entries[1:]):
            days = (second_date - first_date).total_seconds() / 86400
            if days >= 0:
                transitions.append((first_stage, days))

        description = (app.job_description or "") + " " + (app.job_title or "")
        techs = _techs_with_cache(description, tech_cache) if tech_cache is not None else _extract_techs(description)
        stats.append(
            {
                "app": app,
                "responded": responded,
                "interviewed": interviewed,
                "offered": app.status == "offered",
                "rejected": app.status == "rejected",
                "first_response_days": first_response_days,
                "transitions": transitions,
                "techs": techs,
            }
        )
    return stats


def _group_counts(stats: list[dict]) -> dict:
    """Applications, responses, interviews and offers for one cohort."""
    return {
        "applications": len(stats),
        "responses": sum(1 for s in stats if s["responded"]),
        "interviews": sum(1 for s in stats if s["interviewed"]),
        "offers": sum(1 for s in stats if s["offered"]),
    }


def _cohort_item(counts: dict) -> dict:
    whole = counts["applications"]
    return {
        "applications": whole,
        "sample_size": whole,
        "responses": counts["responses"],
        "response_rate": _rate(counts["responses"], whole),
        "interviews": counts["interviews"],
        "interview_rate": _rate(counts["interviews"], whole),
        "offers": counts["offers"],
        "offer_rate": _rate(counts["offers"], whole),
    }


def _grouped_stats(stats: list[dict], key_fn) -> list[dict]:
    buckets: dict = defaultdict(list)
    for item in stats:
        buckets[key_fn(item)].append(item)
    result = []
    for key, items in buckets.items():
        result.append({"key": key, "items": items, **_cohort_item(_group_counts(items))})
    return result


def _filter_options(db: Session, stages, tech_cache: dict | None = None) -> dict:
    """The full (unfiltered) universe of values the UI can filter by."""
    pipeline = _pipeline_query(db)

    resume_rows = (
        pipeline.with_entities(Application.resume_id, func.count(Application.id))
        .group_by(Application.resume_id)
        .all()
    )
    resume_ids = [rid for rid, _count in resume_rows if rid is not None]
    resume_names = {}
    if resume_ids:
        resume_names = {
            row.id: row.name
            for row in db.query(Resume).filter(Resume.id.in_(resume_ids)).all()
        }
    resumes = [
        {"id": rid, "name": resume_names.get(rid) or "Resume", "applications": count}
        for rid, count in resume_rows
        if rid is not None
    ]
    no_resume = next((count for rid, count in resume_rows if rid is None), 0)
    resumes.sort(key=lambda item: -item["applications"])

    platform_rows = (
        pipeline.with_entities(Application.platform_id, func.count(Application.id))
        .group_by(Application.platform_id)
        .all()
    )
    platform_ids = [pid for pid, _count in platform_rows]
    platform_names = {}
    if platform_ids:
        platform_names = {
            row.id: row.name
            for row in db.query(JobPlatform).filter(JobPlatform.id.in_(platform_ids)).all()
        }
    platforms = [
        {"id": pid, "name": platform_names.get(pid) or "Platform", "applications": count}
        for pid, count in platform_rows
    ]
    platforms.sort(key=lambda item: -item["applications"])

    seniority_groups: dict = defaultdict(lambda: {"label": None, "count": 0})
    tech_counts: dict = defaultdict(int)
    rows = pipeline.with_entities(
        Application.seniority, Application.job_description, Application.job_title
    ).all()
    for seniority, job_description, job_title in rows:
        label = _seniority_label(seniority)
        key = fold(label)
        if seniority_groups[key]["label"] is None:
            seniority_groups[key]["label"] = label
        seniority_groups[key]["count"] += 1
        description = (job_description or "") + " " + (job_title or "")
        techs = _techs_with_cache(description, tech_cache) if tech_cache is not None else _extract_techs(description)
        for tech in techs:
            tech_counts[tech] += 1
    seniorities = [
        {"seniority": group["label"], "applications": group["count"]}
        for group in seniority_groups.values()
    ]
    seniorities.sort(key=lambda item: (-item["applications"], item["seniority"]))
    technologies = [
        {"technology": tech, "applications": count}
        for tech, count in sorted(tech_counts.items(), key=lambda item: -item[1])[:80]
    ]

    return {
        "resumes": resumes,
        "resumes_without": no_resume,
        "platforms": platforms,
        "seniorities": seniorities,
        "technologies": technologies,
        "statuses": list(STATUSES),
    }


def _overview_metric(field: str, stats: list[dict]) -> int:
    return sum(1 for item in stats if item[field])


def overview(
    db: Session,
    *,
    resume_id: Optional[int] = None,
    platform_id: Optional[int] = None,
    seniority: Optional[str] = None,
    technology: Optional[str] = None,
    status: Optional[str] = None,
) -> dict:
    """Full pipeline metrics with sample sizes and available filter values."""
    stages = list_stages(db)

    query = _pipeline_query(db)
    if resume_id is not None:
        query = query.filter(Application.resume_id == resume_id)
    if platform_id is not None:
        query = query.filter(Application.platform_id == platform_id)
    if seniority is not None:
        if seniority == UNKNOWN_SENTINEL:
            query = query.filter(or_(Application.seniority.is_(None), Application.seniority == ""))
        else:
            query = query.filter(func.lower(func.coalesce(Application.seniority, "")) == seniority.lower())
    if status in STATUSES:
        query = query.filter(Application.status == status)

    apps = query.order_by(Application.applied_at.desc()).all()
    tech_cache: dict = {}
    stats = _compute_application_stats(db, apps, stages, tech_cache)

    if technology is not None:
        wanted = technology.lower()
        stats = [item for item in stats if wanted in (tech.lower() for tech in item["techs"])]

    # Summary over the (filtered) cohort.
    total = len(stats)
    responses = _overview_metric("responded", stats)
    interviews = _overview_metric("interviewed", stats)
    offers = _overview_metric("offered", stats)
    rejections = _overview_metric("rejected", stats)
    first_response_days = [s["first_response_days"] for s in stats if s["first_response_days"] is not None]
    saved_total = (
        db.query(func.count(Application.id))
        .filter(Application.archived_at.is_(None), Application.status == "saved")
        .scalar()
        or 0
    )

    summary = {
        "total_applications": total,
        "sample_size": total,
        "total_saved": saved_total,
        "responses": responses,
        "response_rate": _rate(responses, total),
        "interviews": interviews,
        "interview_rate": _rate(interviews, total),
        "offers": offers,
        "offer_rate": _rate(offers, total),
        "rejections": rejections,
        "rejection_rate": _rate(rejections, total),
        "avg_days_to_response": round(sum(first_response_days) / len(first_response_days), 1) if first_response_days else None,
    }

    # Cohorts by resume, platform, seniority and technology.
    def by_resume_key(item):
        return item["app"].resume_id

    by_resume = []
    resume_buckets = _grouped_stats(stats, by_resume_key)
    resume_ids = [bucket["key"] for bucket in resume_buckets if bucket["key"] is not None]
    resume_names = {}
    if resume_ids:
        resume_names = {row.id: row.name for row in db.query(Resume).filter(Resume.id.in_(resume_ids)).all()}
    for bucket in resume_buckets:
        resume_id = bucket["key"]
        first_response = [s["first_response_days"] for s in bucket["items"] if s["first_response_days"] is not None]
        dates = [s["app"].applied_at for s in bucket["items"]]
        by_resume.append(
            {
                "resume_id": resume_id,
                "name": resume_names.get(resume_id) if resume_id is not None else "No resume attached",
                "has_resume": resume_id is not None,
                "first_used": min(dates).date().isoformat() if dates else None,
                "last_used": max(dates).date().isoformat() if dates else None,
                "avg_days_to_response": round(sum(first_response) / len(first_response), 1) if first_response else None,
                **_cohort_item(_group_counts(bucket["items"])),
            }
        )
    by_resume.sort(key=lambda item: (-item["applications"], item["name"]))

    def by_platform_key(item):
        return item["app"].platform_id

    by_platform = []
    platform_buckets = _grouped_stats(stats, by_platform_key)
    platform_ids = [bucket["key"] for bucket in platform_buckets]
    platform_names = {}
    if platform_ids:
        platform_names = {row.id: row.name for row in db.query(JobPlatform).filter(JobPlatform.id.in_(platform_ids)).all()}
    for bucket in platform_buckets:
        by_platform.append(
            {
                "platform_id": bucket["key"],
                "name": platform_names.get(bucket["key"]) or "Platform",
                **_cohort_item(_group_counts(bucket["items"])),
            }
        )
    by_platform.sort(key=lambda item: -item["applications"])

    def by_seniority_key(item):
        return fold(_seniority_label(item["app"].seniority))

    by_seniority = []
    seniority_buckets = _grouped_stats(stats, by_seniority_key)
    for bucket in seniority_buckets:
        label = _seniority_label(bucket["items"][0]["app"].seniority)
        by_seniority.append(
            {"seniority": label, **_cohort_item(_group_counts(bucket["items"]))}
        )
    by_seniority.sort(key=lambda item: -item["applications"])

    tech_buckets: dict = defaultdict(list)
    for item in stats:
        for tech in item["techs"]:
            tech_buckets[tech].append(item)
    by_technology = [
        {"technology": tech, **_cohort_item(_group_counts(items))}
        for tech, items in sorted(tech_buckets.items(), key=lambda kv: -len(kv[1]))
    ][:80]

    # Average time spent in each stage, with the sample size.
    totals: dict = defaultdict(float)
    counts: dict = defaultdict(int)
    for item in stats:
        for stage, days in item["transitions"]:
            totals[stage] += days
            counts[stage] += 1
    ordered = [stage.name for stage in stages]
    for name in sorted(totals):
        if name not in ordered:
            ordered.append(name)
    stage_duration = [
        {
            "stage": name,
            "avg_days": round(totals[name] / counts[name], 1),
            "sample_size": counts[name],
        }
        for name in ordered
        if counts.get(name)
    ]

    # Skills demand across saved jobs (the wish list, not the pipeline).
    skills_demand = _skills_demand(db)

    return {
        "summary": summary,
        "by_resume": by_resume,
        "by_platform": by_platform,
        "by_seniority": by_seniority,
        "by_technology": by_technology,
        "stage_duration": stage_duration,
        "skills_demand": skills_demand,
        "filters": _filter_options(db, stages, tech_cache),
        "definitions": {
            "response": "The company replied: the application moved past its first stage or reached a final status.",
            "interview": "The application reached an interview, assessment or offer stage, or was offered.",
            "sample_size": "The number of applications used as the denominator for each rate.",
        },
    }


def _skills_demand(db: Session) -> list[dict]:
    saved = (
        db.query(Application)
        .filter(
            Application.archived_at.is_(None),
            Application.status == "saved",
            Application.job_description.isnot(None),
            Application.job_description != "",
        )
        .all()
    )
    demand: dict = defaultdict(lambda: {"postings": 0, "weight": 0})
    for job in saved:
        seen: set = set()
        for term in extract(job.job_description or ""):
            key = concept(term.label)
            if key in _KNOWN_CONCEPTS and key not in seen:
                seen.add(key)
                demand[key]["postings"] += 1
                demand[key]["weight"] += term.weight
    return [
        {"skill": key, "postings": value["postings"], "weight": value["weight"]}
        for key, value in sorted(
            demand.items(), key=lambda item: (-item[1]["postings"], -item[1]["weight"], item[0])
        )
    ][:60]


# --- Profile and resume loading -------------------------------------------

def _load_profile(db: Session) -> dict:
    skill_names: list[str] = []
    groups = (
        db.query(SkillGroup)
        .options(selectinload(SkillGroup.items))
        .order_by(SkillGroup.display_order, SkillGroup.id)
        .all()
    )
    for group in groups:
        for item in group.items:
            if item.name:
                skill_names.append(item.name)

    experiences = (
        db.query(ExperienceEntry)
        .options(selectinload(ExperienceEntry.bullets))
        .order_by(ExperienceEntry.display_order, ExperienceEntry.id)
        .all()
    )
    today = date.today()
    total_days = 0
    seniority_ranks: list[int] = []
    for entry in experiences:
        if entry.start_date:
            end = entry.end_date or (today if entry.is_current else None) or entry.start_date
            if end >= entry.start_date:
                total_days += (end - entry.start_date).days
        rank = _seniority_rank(entry.seniority)
        if rank is not None:
            seniority_ranks.append(rank)

    fields: dict = {str(row.label).strip().lower(): row.value for row in db.query(ProfileData).all()}

    return {
        "skills": skill_names,
        "skill_concepts": {concept(name) for name in skill_names},
        "years": round(total_days / 365.0, 1),
        "seniority_rank": max(seniority_ranks) if seniority_ranks else None,
        "preferences": _extract_preferences(fields),
        "text": profile_text(db, "en"),
    }


_PREFERENCE_LABELS = {
    "work_mode": {"work mode", "work_mode", "work modality", "modalidade", "preferred work mode", "remote/hybrid/onsite"},
    "contract": {"contract", "contract type", "contract_type", "regime", "tipo de contrato", "employment type"},
    "salary": {"salary expectation", "expected salary", "desired salary", "target salary", "salary", "salário", "pretensão salarial", "pretensao salarial"},
    "role": {"desired role", "target role", "cargo desejado", "cargo alvo", "objective", "objetivo"},
}


def _extract_preferences(fields: dict) -> dict:
    preferences: dict = {}
    for key, labels in _PREFERENCE_LABELS.items():
        value = next((fields[label] for label in labels if fields.get(label)), None)
        if value is not None:
            preferences[key] = value
    return preferences


def _load_cv_text(db: Session, resume_id: Optional[int], fallback_text: Optional[str] = None) -> tuple[str, Optional[str], bool]:
    """Return (text, resume_name, missing) using the profile as a fallback.

    ``missing`` is True when no resume could be read and the profile text was
    used instead, so the report can be honest about what it scored.
    """
    def profile_fallback() -> str:
        return fallback_text if fallback_text is not None else profile_text(db, "en")

    if resume_id is None:
        return profile_fallback(), None, True

    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if resume is None:
        raise HTTPException(status_code=404, detail="Resume not found")
    if resume.archived_at is not None:
        raise HTTPException(status_code=404, detail="Resume is archived")

    try:
        from app.services.resume_files import MAX_FILE, read_resume

        path = get_file_path(resume.file_path)
        if not os.path.exists(path):
            return profile_fallback(), resume.name, True
        with open(path, "rb") as file:
            data = file.read(MAX_FILE + 1)
        text = read_resume(data).get("text")
        if not text:
            return profile_fallback(), resume.name, True
        return text, resume.name, False
    except HTTPException:
        raise
    except Exception:
        return profile_fallback(), resume.name, True


# --- Dimension scoring -----------------------------------------------------

def _dimension(key: str, label: str, weight: int, score: Optional[int], summary: str,
               evidence: Optional[list] = None, gaps: Optional[list] = None,
               missing: Optional[list] = None) -> dict:
    return {
        "key": key,
        "label": label,
        "weight": weight,
        "score": score,
        "summary": summary,
        "evidence": evidence or [],
        "gaps": gaps or [],
        "missing": missing or [],
    }


def _technical_dimension(job: Application, profile: dict, cv_text: str, full: bool, cached_terms=None) -> dict:
    description = (job.job_description or "") + " " + (job.job_title or "")
    terms = list(cached_terms) if cached_terms is not None else extract(description)
    if not terms:
        return _dimension(
            "technical", "Technical compatibility", 30, None,
            "No job description to compare against.",
            missing=["Add a job description to evaluate technical fit."],
        )

    matches = evidence(terms, cv_text)
    matched: list[dict] = []
    gaps: list[dict] = []
    covered_weight = 0
    for term, match in zip(terms, matches):
        is_match = bool(match["proof"]) or concept(term.label) in profile["skill_concepts"]
        entry = {"label": term.label, "weight": term.weight}
        if is_match:
            covered_weight += term.weight
            matched.append(entry)
        else:
            gaps.append(entry)

    total_weight = sum(term.weight for term in terms) or 1
    score = round(covered_weight / total_weight * 100)

    top_matched = [item["label"] for item in matched[:8]]
    top_gaps = [item["label"] for item in gaps[:8]]
    summary = f"{len(matched)} of {len(terms)} required skills found in your profile and CV."

    if not full:
        return _dimension("technical", "Technical compatibility", 30, score, summary,
                          missing=["Some required skills are missing."] if gaps else [])
    return _dimension(
        "technical", "Technical compatibility", 30, score, summary,
        evidence=[{"label": label} for label in top_matched],
        gaps=[{"label": label} for label in top_gaps],
        missing=[] if gaps else [],
    )


def _experience_dimension(job: Application, profile: dict) -> dict:
    description = (job.job_description or "") + " " + (job.job_title or "")
    required = _required_years(description)
    candidate = profile["years"]

    if required is None:
        if candidate > 0:
            return _dimension(
                "experience", "Experience", 20, 100,
                f"No explicit years requirement; your profile records ~{candidate:g} years.",
                evidence=[f"~{candidate:g} years of recorded experience"],
            )
        return _dimension(
            "experience", "Experience", 20, None,
            "The job has no explicit years requirement and no experience is recorded in your profile.",
            missing=["Record your experience dates in the profile for an experience score."],
        )

    score = min(100, round(candidate / required * 100)) if required else 100
    relation = "meets or exceeds" if candidate >= required else "is below"
    summary = (
        f"The job asks for ~{required} years; your profile shows ~{candidate:g} years, "
        f"which {relation} the requirement."
    )
    evidence = [f"~{candidate:g} years recorded"] if candidate > 0 else []
    gaps = [f"Job asks for ~{required} years"] if candidate < required else []
    missing = ["Add start and end dates to your experience entries."] if candidate <= 0 else []
    return _dimension("experience", "Experience", 20, score, summary,
                      evidence=evidence, gaps=gaps, missing=missing)


def _seniority_dimension(job: Application, profile: dict) -> dict:
    job_rank = _seniority_rank(job.seniority)
    candidate_rank = profile["seniority_rank"]
    job_label = _seniority_label(job.seniority)

    if job_rank is None:
        score = 100 if candidate_rank is not None else None
        return _dimension(
            "seniority", "Seniority", 15, score,
            "The job does not specify a seniority level.",
            missing=["No seniority recorded on the job or in your profile."] if candidate_rank is None else [],
        )
    if candidate_rank is None:
        return _dimension(
            "seniority", "Seniority", 15, None,
            f"The job targets {job_label} but no seniority is recorded in your profile.",
            gaps=[f"Job targets {job_label} seniority"],
            missing=["Set a seniority on your experience entries."],
        )

    score = 100 if candidate_rank >= job_rank else round(candidate_rank / job_rank * 100)
    if candidate_rank >= job_rank:
        summary = f"Your seniority meets or exceeds the {job_label} target."
    else:
        summary = f"Your recorded seniority is below the {job_label} target."
    return _dimension(
        "seniority", "Seniority", 15, score, summary,
        evidence=[f"Profile seniority level {candidate_rank}"] if score == 100 else [],
        gaps=[f"Job targets {job_label}"] if score < 100 else [],
    )


def _preferences_dimension(job: Application, profile: dict) -> dict:
    prefs = profile["preferences"]
    signals: list[dict] = []

    def add(signal: str, candidate_value, job_value, matched: Optional[bool], note: str):
        signals.append(
            {"signal": signal, "candidate": candidate_value, "job": job_value,
             "matched": matched, "note": note}
        )

    if job.work_mode:
        candidate = prefs.get("work_mode")
        if candidate:
            matched = _work_mode_matches(candidate, job.work_mode)
            add("work_mode", candidate, job.work_mode, matched,
                "Matches" if matched else "Differs")
        else:
            add("work_mode", None, job.work_mode, None, "No preference recorded")

    if job.contract_type:
        candidate = prefs.get("contract")
        if candidate:
            matched = fold(candidate) == fold(job.contract_type) or fold(candidate) in fold(job.contract_type)
            add("contract", candidate, job.contract_type, matched,
                "Matches" if matched else "Differs")
        else:
            add("contract", None, job.contract_type, None, "No preference recorded")

    if job.salary is not None:
        candidate = prefs.get("salary")
        if candidate:
            matched = _salary_matches(candidate, job.salary)
            # Compare the private expectation internally, but never put either
            # exact amount into a report that may be printed or sent to an LLM.
            add("salary", None, None, matched,
                "Within 15% of profile expectation" if matched else "Below profile expectation")
        else:
            add("salary", None, None, None, "No expectation recorded")

    comparable = [signal for signal in signals if signal["matched"] is not None]
    if not comparable:
        return _dimension(
            "preferences", "Personal preferences", 10, None,
            "No comparable preferences were found. Record a work mode, contract or salary preference in your profile.",
            missing=["Add preferences (work mode, contract, salary) to your profile."],
        )

    matched_count = sum(1 for signal in comparable if signal["matched"])
    score = round(matched_count / len(comparable) * 100)
    summary = f"{matched_count} of {len(comparable)} stated preferences match this job."
    evidence = []
    gaps = []
    for signal in comparable:
        if signal["signal"] == "salary":
            (evidence if signal["matched"] else gaps).append(
                "Listed compensation is within 15% of the profile expectation."
                if signal["matched"] else "Listed compensation is below the profile expectation."
            )
        elif signal["matched"]:
            evidence.append(f"{signal['signal'].replace('_', ' ')}: {signal['candidate']}")
        else:
            gaps.append(f"{signal['signal'].replace('_', ' ')}: job is {signal['job']}")
    missing = [f"No {s['signal'].replace('_', ' ')} preference recorded" for s in signals if s["matched"] is None]
    return _dimension("preferences", "Personal preferences", 10, score, summary,
                      evidence=evidence, gaps=gaps, missing=missing)


def _work_mode_matches(candidate: str, job_mode: str) -> bool:
    from app.core.constants import normalize_work_mode

    try:
        return normalize_work_mode(candidate) == normalize_work_mode(job_mode)
    except ValueError:
        return fold(candidate) == fold(job_mode)


def _salary_matches(candidate: str, job_salary: Decimal) -> bool:
    numbers = re.findall(r"\d[\d.,\s]*", candidate or "")
    if not numbers:
        return False
    try:
        candidate_number = float(numbers[0].replace(",", "").replace(" ", ""))
    except ValueError:
        return False
    job_number = float(job_salary)
    return candidate_number <= job_number * 1.15


def _coverage_dimension(job: Application, cv_text: str, full: bool, cached_terms=None) -> dict:
    description = (job.job_description or "") + " " + (job.job_title or "")
    terms = list(cached_terms) if cached_terms is not None else extract(description)
    if not terms:
        return _dimension(
            "coverage", "CV coverage", 25, None,
            "No job description to measure coverage against.",
            missing=["Add a job description."],
        )
    report = analyze(terms, cv_text, detailed=full)
    score = int(report["coverage"])
    uncovered = [item["label"] for item in report["terms"] if not item["proof"]][:8]
    summary = f"Your CV mentions {report['coverage']}% of the skills the job asks for."
    if not full:
        return _dimension("coverage", "CV coverage", 25, score, summary,
                          missing=["Some job skills are not mentioned in the CV."] if uncovered else [])
    return _dimension(
        "coverage", "CV coverage", 25, score, summary,
        evidence=[{"label": item["label"]} for item in report["terms"] if item["proof"]][:8],
        gaps=[{"label": label} for label in uncovered],
        missing=[] if uncovered else [],
    )


def _score_job(job: Application, profile: dict, cv_text: str, full: bool) -> dict:
    terms = extract((job.job_description or "") + " " + (job.job_title or ""))
    dimensions = [
        _technical_dimension(job, profile, cv_text, full, terms),
        _experience_dimension(job, profile),
        _seniority_dimension(job, profile),
        _preferences_dimension(job, profile),
        _coverage_dimension(job, cv_text, full, terms),
    ]

    scored = [dim for dim in dimensions if dim["score"] is not None]
    if scored:
        total_weight = sum(dim["weight"] for dim in scored)
        overall = round(sum(dim["score"] * dim["weight"] for dim in scored) / total_weight)
    else:
        overall = None

    missing_data = [note for dim in dimensions for note in dim["missing"]]
    report = {
        "overall_score": overall,
        "verdict": _verdict(overall, len(scored)),
        "dimensions": dimensions,
        "missing_data": missing_data,
    }
    if not full:
        report["dimensions"] = [
            {key: dim[key] for key in ("key", "label", "weight", "score", "summary")}
            for dim in dimensions
        ]
    return report


def _verdict(score: Optional[int], available: int) -> str:
    if score is None or available < 2:
        return "not enough data"
    if score >= 80:
        return "strong match"
    if score >= 65:
        return "good match"
    if score >= 50:
        return "partial match"
    if score >= 35:
        return "weak match"
    return "limited match"


# --- Public functions ------------------------------------------------------

def _job_brief(job: Application, platform_names: dict) -> dict:
    return {
        "id": job.id,
        "job_title": job.job_title,
        "company": job.company,
        "seniority": _seniority_label(job.seniority),
        "work_mode": job.work_mode,
        "contract_type": job.contract_type,
        "status": job.status,
        "current_stage": job.current_stage,
        "platform": platform_names.get(job.platform_id),
        "applied_at": job.applied_at.date().isoformat() if job.applied_at else None,
        "has_description": bool((job.job_description or "").strip()),
    }


def match_job(db: Session, job_id: int, resume_id: Optional[int] = None) -> dict:
    """A transparent, per-dimension match report for one job."""
    job = db.query(Application).filter(Application.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    profile = _load_profile(db)
    cv_text, resume_name, cv_missing = _load_cv_text(db, resume_id, profile["text"])
    report = _score_job(job, profile, cv_text, full=True)

    platform_names = {}
    if job.platform_id:
        platform = db.query(JobPlatform).filter(JobPlatform.id == job.platform_id).first()
        if platform:
            platform_names[job.platform_id] = platform.name

    return {
        "job": _job_brief(job, platform_names),
        "resume": {"id": resume_id, "name": resume_name, "used_profile_fallback": cv_missing},
        **report,
    }


def compare_jobs(db: Session, resume_id: Optional[int] = None, limit: int = 100) -> dict:
    """Rank all eligible saved jobs, returning only the requested short summaries."""
    limit = min(max(limit, 1), 100)
    candidates = (
        db.query(Application)
        .filter(
            Application.status == "saved",
            Application.archived_at.is_(None),
            Application.job_description.isnot(None),
            Application.job_description != "",
        )
        .order_by(Application.id.desc())
    )
    count = candidates.count()
    jobs = candidates.all()

    profile = _load_profile(db)
    cv_text, resume_name, cv_missing = _load_cv_text(db, resume_id, profile["text"])

    platform_ids = {job.platform_id for job in jobs if job.platform_id}
    platform_names = {}
    if platform_ids:
        platform_names = {row.id: row.name for row in db.query(JobPlatform).filter(JobPlatform.id.in_(platform_ids)).all()}

    ranked = []
    for job in jobs:
        report = _score_job(job, profile, cv_text, full=False)
        ranked.append({**_job_brief(job, platform_names), **report})

    ranked.sort(key=lambda item: (item["overall_score"] is None, -(item["overall_score"] or 0)))
    return {
        "resume": {"id": resume_id, "name": resume_name, "used_profile_fallback": cv_missing},
        "count": count,
        "jobs": ranked[:limit],
    }
