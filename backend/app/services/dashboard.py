from collections import defaultdict

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.application_history import ApplicationHistory
from app.models.job_platform import JobPlatform
from app.schemas.dashboard import (
    DashboardSummary,
    HeatmapItem,
    PlatformRankingItem,
    RecentApplicationItem,
    StageAvg,
    StatusDistributionItem,
)


def get_summary(db: Session) -> DashboardSummary:
    total = (
        db.query(func.count(Application.id))
        .filter(Application.archived_at.is_(None))
        .scalar()
        or 0
    )

    responded_subquery = (
        db.query(ApplicationHistory.application_id)
        .join(Application, Application.id == ApplicationHistory.application_id)
        .filter(
            Application.archived_at.is_(None),
            ApplicationHistory.stage != "application",
        )
        .distinct()
        .subquery()
    )
    responded = db.query(func.count()).select_from(responded_subquery).scalar() or 0
    response_rate = round((responded / total * 100), 1) if total > 0 else 0.0

    # Time between consecutive stages, computed in Python so the query works
    # identically on SQLite without EXTRACT/date_trunc.
    history_rows = (
        db.query(
            ApplicationHistory.application_id,
            ApplicationHistory.stage,
            ApplicationHistory.date,
        )
        .join(Application, Application.id == ApplicationHistory.application_id)
        .filter(Application.archived_at.is_(None))
        .order_by(ApplicationHistory.application_id, ApplicationHistory.date)
        .all()
    )
    by_application: dict[int, list] = defaultdict(list)
    for row in history_rows:
        by_application[row.application_id].append((row.date, row.stage))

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
        .filter(Application.archived_at.is_(None), Application.status == "offered")
        .scalar()
        or 0
    )

    total_rejections = (
        db.query(func.count(Application.id))
        .filter(Application.archived_at.is_(None), Application.status == "rejected")
        .scalar()
        or 0
    )

    return DashboardSummary(
        total_applications=total,
        total_offers=total_offers,
        total_rejections=total_rejections,
        response_rate=response_rate,
        avg_days_per_stage=avg_days_per_stage,
    )


def get_status_distribution(db: Session) -> list[StatusDistributionItem]:
    rows = (
        db.query(Application.current_stage, func.count(Application.id).label("count"))
        .filter(Application.archived_at.is_(None))
        .group_by(Application.current_stage)
        .order_by(func.count(Application.id).desc())
        .all()
    )
    return [StatusDistributionItem(stage=row.current_stage, count=row.count) for row in rows]


def get_recent_applications(db: Session) -> list[RecentApplicationItem]:
    rows = (
        db.query(Application)
        .filter(Application.archived_at.is_(None))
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
        .filter(Application.archived_at.is_(None))
        .group_by(JobPlatform.id, JobPlatform.name)
        .all()
    )
    offer_rows = (
        db.query(Application.platform_id, func.count(func.distinct(Application.id)))
        .join(ApplicationHistory, ApplicationHistory.application_id == Application.id)
        .filter(Application.archived_at.is_(None), ApplicationHistory.stage == "offer")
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
        .filter(Application.archived_at.is_(None))
        .group_by(day)
        .order_by(day)
        .all()
    )
    return [HeatmapItem(date=str(row.date), count=row.count) for row in rows]
