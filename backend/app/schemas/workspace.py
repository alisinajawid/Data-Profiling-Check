"""Responses for accounts, workspaces, datasets and saved analyses (A1)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.dataset import FileFormat


class WorkspaceOut(BaseModel):
    id: UUID
    name: str
    created_at: datetime


class MeResponse(BaseModel):
    user_id: UUID
    email: str | None
    auth_mode: str = Field(description="'dev' (no sign-in, local only) or 'supabase'.")
    workspaces: list[WorkspaceOut]


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class DatasetVersionOut(BaseModel):
    number: int
    parent_number: int | None
    created_by: str = Field(description="'upload' for version 1; the step name for later versions.")
    row_count: int
    column_count: int
    columns: list[str]
    created_at: datetime


class AnalysisSummary(BaseModel):
    id: UUID = Field(description="Equals the report's report_id; open it at GET /api/analyses/{id}.")
    dataset_id: UUID
    version_number: int
    checks_failed: int
    quality_issue_count: int
    anomaly_flag_count: int
    processing_time_ms: float
    created_at: datetime


class DatasetOut(BaseModel):
    id: UUID
    workspace_id: UUID
    file_name: str
    file_format: FileFormat
    size_bytes: int
    sheet_name: str | None
    current_version: int
    status: str = Field(description="active, expired (time limit) or deleted (on request).")
    created_at: datetime
    expires_at: datetime
    versions: list[DatasetVersionOut]
    analyses: list[AnalysisSummary]


class DatasetListResponse(BaseModel):
    items: list[DatasetOut]
    total: int
