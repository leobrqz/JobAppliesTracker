from collections import defaultdict

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.application_history import ApplicationHistory
from app.models.job_platform import JobPlatform
from app.services.stage import list_stages
from app.schemas.dashboard import (
    DashboardSummary,
    HeatmapItem,
    PlatformRankingItem,
    RecentApplicationItem,
    StageAvg,
    StatusDistributionItem,
)


def get_summary(db: Session, *, filters: tuple = ()) -> DashboardSummary:
    # Saved jobs are pre-application bookmarks, not part of the pipeline.
    pipeline_filter = (
        *filters,
        Application.archived_at.is_(None),
        Application.status != "saved",
    )
    total = (
        db.query(func.count(Application.id))
        .filter(*pipeline_filter)
        .scalar()
        or 0
    )
    total_saved = (
        db.query(func.count(Application.id))
        .filter(*filters, Application.archived_at.is_(None), Application.status == "saved")
        .scalar()
        or 0
    )

    status_rows = (
        db.query(Application.id, Application.status).filter(*pipeline_filter).all()
    )
    status_by_id = {row.id: row.status for row in status_rows}

    # Time between consecutive stages, computed in Python so the query works
    # identically on SQLite without EXTRACT/date_trunc.
    history_rows = (
        db.query(
            ApplicationHistory.application_id,
            ApplicationHistory.stage,
            ApplicationHistory.date,
        )
        .join(Application, Application.id == ApplicationHistory.application_id)
        .filter(*pipeline_filter)
        .order_by(ApplicationHistory.application_id, ApplicationHistory.date)
        .all()
    )
    by_application: dict[int, list] = defaultdict(list)
    for row in history_rows:
        by_application[row.application_id].append((row.date, row.stage))

    responded_ids: set[int] = set()
    first_response_days: list[float] = []
    for application_id, entries in by_application.items():
        entries.sort(key=lambda entry: entry[0])
        stages = {stage for _date, stage in entries}
        status = status_by_id.get(application_id)
        # A custom first stage makes "stage != application" unreliable; any
        # extra stage or a final status means the company replied.
        progressed = len(stages) > 1 or status in ("rejected", "offered", "closed")
        if not progressed:
            continue
        responded_ids.add(application_id)
        if len(entries) > 1:
            days = (entries[1][0] - entries[0][0]).total_seconds() / 86400
            if days >= 0:
                first_response_days.append(days)

    responded = len(responded_ids)
    response_rate = round((responded / total * 100), 1) if total > 0 else 0.0
    no_response = sum(
        1
        for application_id, status in status_by_id.items()
        if application_id not in responded_ids and status in ("active", "in_progress")
    )
    avg_days_to_response = (
        round(sum(first_response_days) / len(first_response_days), 1)
        if first_response_days
        else None
    )

    totals: dict[str, float] = defaultdict(float)
    counts: dict[str, int] = defaultdict(int)
    for entries in by_application.values():
        entries.sort(key=lambda entry: entry[0])
        for (date, stage), (next_date, _next_stage) in zip(entries, entries[1:]):
            days = (next_date - date).total_seconds() / 86400
            if days < 0:
                continue
            totals[stage] += days
            counts[stage] += 1

    avg_days_per_stage = sorted(
        (
            StageAvg(stage=stage, avg_days=round(totals[stage] / counts[stage], 1))
            for stage in totals
            if counts[stage] > 0
        ),
        key=lambda item: item.avg_days,
        reverse=True,
    )

    total_offers = (
        db.query(func.count(Application.id))
        .filter(*pipeline_filter, Application.status == "offered")
        .scalar()
        or 0
    )

    total_rejections = (
        db.query(func.count(Application.id))
        .filter(*pipeline_filter, Application.status == "rejected")
        .scalar()
        or 0
    )

    conversion_rate = round((total_offers / total * 100), 1) if total > 0 else 0.0

    return DashboardSummary(
        total_applications=total,
        total_saved=total_saved,
        total_offers=total_offers,
        total_rejections=total_rejections,
        response_rate=response_rate,
        avg_days_per_stage=avg_days_per_stage,
        conversion_rate=conversion_rate,
        total_no_response=no_response,
        avg_days_to_response=avg_days_to_response,
    )


def get_status_distribution(db: Session) -> list[StatusDistributionItem]:
    rows = (
        db.query(Application.current_stage, func.count(Application.id).label("count"))
        .filter(Application.archived_at.is_(None), Application.status != "saved")
        .group_by(Application.current_stage)
        .all()
    )
    counts = {row.current_stage: row.count for row in rows}
    ordered = [stage.name for stage in list_stages(db)]
    for name in sorted(counts):
        if name not in ordered:
            ordered.append(name)
    return [
        StatusDistributionItem(stage=name, count=int(counts[name]))
        for name in ordered
        if counts.get(name)
    ]


def get_recent_applications(db: Session) -> list[RecentApplicationItem]:
    rows = (
        db.query(Application)
        .filter(Application.archived_at.is_(None), Application.status != "saved")
        .order_by(Application.applied_at.desc())
        .limit(10)
        .all()
    )
    return [
        RecentApplicationItem(
            id=row.id,
            job_title=row.job_title,
            company=row.company,
            status=row.status,
            current_stage=row.current_stage,
            applied_at=row.applied_at,
        )
        for row in rows
    ]


def get_platform_ranking(db: Session) -> list[PlatformRankingItem]:
    totals = (
        db.query(JobPlatform.id, JobPlatform.name, func.count(Application.id))
        .join(Application, Application.platform_id == JobPlatform.id)
        .filter(Application.archived_at.is_(None), Application.status != "saved")
        .group_by(JobPlatform.id, JobPlatform.name)
        .all()
    )
    # Count the same way as the summary: a final status, not a hardcoded
    # "offer" stage name that users can rename or delete in Settings.
    offer_rows = (
        db.query(Application.platform_id, func.count(Application.id))
        .filter(
            Application.archived_at.is_(None),
            Application.status != "saved",
            Application.status == "offered",
        )
        .group_by(Application.platform_id)
        .all()
    )
    offers = {platform_id: count for platform_id, count in offer_rows}

    items = [
        PlatformRankingItem(
            id=platform_id,
            name=name,
            total=total,
            conversions=offers.get(platform_id, 0),
            conversion_rate=round(offers.get(platform_id, 0) / total * 100, 1) if total else 0.0,
        )
        for platform_id, name, total in totals
    ]
    items.sort(key=lambda item: item.conversion_rate, reverse=True)
    return items


def get_heatmap(db: Session) -> list[HeatmapItem]:
    day = func.date(Application.applied_at)
    rows = (
        db.query(day.label("date"), func.count(Application.id).label("count"))
        .filter(Application.archived_at.is_(None), Application.status != "saved")
        .group_by(day)
        .order_by(day)
        .all()
    )
    return [HeatmapItem(date=str(row.date), count=row.count) for row in rows]
