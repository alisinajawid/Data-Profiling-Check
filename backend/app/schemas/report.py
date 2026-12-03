"""The full analysis report: what the upload endpoint returns and what is saved."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.analysis_config import AnalysisConfig
from app.schemas.anomalies import AnomalyResult
from app.schemas.dataset import DatasetInfo
from app.schemas.profile import DatasetProfile
from app.schemas.quality import CheckResult


class ReportSummary(BaseModel):
    checks_run: int = Field(ge=0)
    checks_failed: int = Field(ge=0)
    checks_skipped: int = Field(ge=0)
    quality_issue_count: int = Field(ge=0, description="Sum of failed_count over all checks.")
    anomaly_flag_count: int = Field(ge=0)


class AnalysisReport(BaseModel):
    report_id: UUID
    created_at: datetime
    dataset: DatasetInfo
    config: AnalysisConfig  # the exact rules used, so a run can be repeated
    profile: DatasetProfile
    quality_checks: list[CheckResult]
    anomalies: list[AnomalyResult]
    summary: ReportSummary
    processing_time_ms: float = Field(ge=0)


class ReportListItem(BaseModel):
    """One row in the report history (Phase 7)."""

    report_id: UUID
    created_at: datetime
    file_name: str
    row_count: int
    quality_issue_count: int
    anomaly_flag_count: int


class ReportListResponse(BaseModel):
    items: list[ReportListItem]
    total: int
