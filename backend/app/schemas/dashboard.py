from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class StageAvg(BaseModel):
    stage: str
    avg_days: float


class DashboardSummary(BaseModel):
    total_applications: int
    total_saved: int = 0
    total_offers: int
    total_rejections: int
    response_rate: float
    avg_days_per_stage: list[StageAvg]
    # Added for the conversion/time/no-response overview. Defaults keep older
    # clients and cached payloads readable.
    conversion_rate: float = 0.0
    total_no_response: int = 0
    avg_days_to_response: Optional[float] = None


class StatusDistributionItem(BaseModel):
    stage: str
    count: int


class RecentApplicationItem(BaseModel):
    id: int
    job_title: str
    company: Optional[str]
    status: str
    current_stage: str
    applied_at: datetime


class PlatformRankingItem(BaseModel):
    id: int
    name: str
    total: int
    conversions: int
    conversion_rate: float


class HeatmapItem(BaseModel):
    date: str
    count: int
