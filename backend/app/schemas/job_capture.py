from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field


class JobCaptureRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    company: Optional[str] = Field(default=None, max_length=255)
    job_title: Optional[str] = Field(default=None, max_length=255)
    exclude_application_id: Optional[int] = None


class CapturedJobFields(BaseModel):
    job_title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    work_mode: Optional[str] = None
    contract_type: Optional[str] = None
    seniority: Optional[str] = None
    salary: Optional[Decimal] = None
    salary_currency: Optional[str] = None
    pay_period: Optional[str] = None
    platform_id: Optional[int] = None
    platform_name: Optional[str] = None
    status: str = "saved"
    current_stage: str = "application"


class DuplicateMatch(BaseModel):
    application_id: int
    job_title: str
    company: Optional[str]
    status: str
    archived: bool
    application_url: Optional[str]
    match_type: Literal["url", "company_role"]


class JobCapturePreviewResponse(BaseModel):
    url: str
    final_url: str
    source: str
    fields: CapturedJobFields
    description: Optional[str]
    warnings: list[str]
    duplicates: list[DuplicateMatch]
