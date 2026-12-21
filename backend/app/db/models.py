"""Database tables (A1). Users live in Supabase Auth; rows here store the user's id.

Ownership chain: workspace.owner_id -> dataset.workspace_id -> version / analysis.
Every query in the API goes through that chain (see services/ownership.py), so a
user can only ever reach their own rows.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# JSONB on PostgreSQL (indexed, compact), plain JSON on SQLite (local dev and tests).
JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)  # Supabase auth user id
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    datasets: Mapped[list[Dataset]] = relationship(back_populates="workspace")


class Dataset(Base):
    """An uploaded file: a session whose working copies expire, while reports remain."""

    __tablename__ = "datasets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    file_name: Mapped[str] = mapped_column(String(255))
    file_format: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sheet_name: Mapped[str | None] = mapped_column(String(255))
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    # active: files available · expired: files removed after the time limit ·
    # deleted: files removed on request. Reports stay in all three cases.
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    workspace: Mapped[Workspace] = relationship(back_populates="datasets")
    versions: Mapped[list[DatasetVersion]] = relationship(
        back_populates="dataset", order_by="DatasetVersion.number", cascade="all, delete-orphan"
    )
    analyses: Mapped[list[Analysis]] = relationship(
        back_populates="dataset", order_by="Analysis.created_at.desc()", cascade="all, delete-orphan"
    )
    steps: Mapped[list[TransformationStep]] = relationship(
        back_populates="dataset", order_by="TransformationStep.to_version", cascade="all, delete-orphan"
    )
    recommendations: Mapped[list[Recommendation]] = relationship(
        back_populates="dataset", order_by="Recommendation.priority", cascade="all, delete-orphan"
    )
    ai_runs: Mapped[list[AIRun]] = relationship(
        back_populates="dataset", order_by="AIRun.created_at", cascade="all, delete-orphan"
    )


class DatasetVersion(Base):
    """One state of the data. Version 1 is the upload; later versions come from
    approved steps (A2), recorded as parent_number + created_by (lineage) and,
    in full, as a TransformationStep row."""

    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("dataset_id", "number", name="uq_dataset_version_number"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int] = mapped_column(Integer)
    parent_number: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[str] = mapped_column(String(120), default="upload")
    row_count: Mapped[int] = mapped_column(Integer)
    column_count: Mapped[int] = mapped_column(Integer)
    columns: Mapped[list] = mapped_column(JSONType)
    storage_key: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    dataset: Mapped[Dataset] = relationship(back_populates="versions")


class Analysis(Base):
    """A saved report. The full AnalysisReport is one JSON document (always read
    whole); the counts beside it make history lists cheap to query."""

    __tablename__ = "analyses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # = report.report_id
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    version_number: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict] = mapped_column(JSONType)
    report: Mapped[dict] = mapped_column(JSONType)
    checks_failed: Mapped[int] = mapped_column(Integer, default=0)
    quality_issue_count: Mapped[int] = mapped_column(Integer, default=0)
    anomaly_flag_count: Mapped[int] = mapped_column(Integer, default=0)
    processing_time_ms: Mapped[float] = mapped_column(default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    dataset: Mapped[Dataset] = relationship(back_populates="analyses")


class TransformationStep(Base):
    """One approved cleaning step (A2): version from_version became to_version.

    The step stays in the history after the dataset's files expire, so every change
    to the data can be audited: what ran, with which parameters, what it changed,
    who approved it and when.
    """

    __tablename__ = "transformation_steps"
    __table_args__ = (UniqueConstraint("dataset_id", "to_version", name="uq_step_to_version"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    from_version: Mapped[int] = mapped_column(Integer)
    to_version: Mapped[int] = mapped_column(Integer)
    operation: Mapped[str] = mapped_column(String(60))
    parameters: Mapped[dict] = mapped_column(JSONType)
    summary: Mapped[str] = mapped_column(Text)
    removes_data: Mapped[bool] = mapped_column(Boolean, default=False)
    rows_before: Mapped[int] = mapped_column(Integer)
    rows_after: Mapped[int] = mapped_column(Integer)
    cells_changed: Mapped[int] = mapped_column(Integer, default=0)
    # Who proposed the step: "user", or "rule" / "ai" when it came from a recommendation (A3, A4).
    source: Mapped[str] = mapped_column(String(20), default="user")
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("recommendations.id", ondelete="SET NULL")
    )
    approved_by: Mapped[uuid.UUID] = mapped_column(Uuid)  # Supabase auth user id
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    dataset: Mapped[Dataset] = relationship(back_populates="steps")


class Recommendation(Base):
    """A suggested fix (or a review request) for one finding of one report (A3).

    Stored so the user's decision (accepted / rejected) persists and so the evaluation
    can count recommendations per rule. `key` identifies the finding inside its report,
    so generating twice for the same report returns the same rows.
    """

    __tablename__ = "recommendations"
    __table_args__ = (UniqueConstraint("analysis_id", "key", name="uq_recommendation_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    version_number: Mapped[int] = mapped_column(Integer)
    key: Mapped[str] = mapped_column(String(160))
    priority: Mapped[int] = mapped_column(Integer)
    rule_id: Mapped[str] = mapped_column(String(60))
    source: Mapped[str] = mapped_column(String(20), default="rule")  # rule | ai
    kind: Mapped[str] = mapped_column(String(20))  # fix | review
    title: Mapped[str] = mapped_column(String(255))
    explanation: Mapped[str] = mapped_column(Text)
    risks: Mapped[list] = mapped_column(JSONType)
    finding: Mapped[dict] = mapped_column(JSONType)
    steps: Mapped[list] = mapped_column(JSONType)
    alternatives: Mapped[list] = mapped_column(JSONType)
    removes_data: Mapped[bool] = mapped_column(Boolean, default=False)
    cells_changed: Mapped[int] = mapped_column(Integer, default=0)
    rows_removed: Mapped[int] = mapped_column(Integer, default=0)
    decision: Mapped[str] = mapped_column(String(20), default="pending")  # pending | accepted | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # AI only (A5): which provider, model and prompt version wrote it, and the run it came from.
    ai_meta: Mapped[dict | None] = mapped_column(JSONType, nullable=True)

    dataset: Mapped[Dataset] = relationship(back_populates="recommendations")


class AIRun(Base):
    """One request for AI recommendations on one report (A5).

    Keeps the outcome even when nothing was shown: which model answered, how many
    suggestions came back, which ones the guardrails blocked and why, or that the AI was
    unavailable and the rule-based suggestions were shown instead. The evaluation (E3)
    counts blocked suggestions from here. No prompt or answer text is stored.
    """

    __tablename__ = "ai_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    version_number: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # ok: every suggestion passed · partial: some blocked · all_blocked · no_suggestions · unavailable
    status: Mapped[str] = mapped_column(String(20))
    task: Mapped[str] = mapped_column(String(40), default="recommend")
    provider: Mapped[str | None] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(120))
    prompt_name: Mapped[str] = mapped_column(String(60))
    prompt_version: Mapped[int] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    findings_sent: Mapped[int] = mapped_column(Integer, default=0)
    suggested: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[int] = mapped_column(Integer, default=0)
    # [{finding_id, title, reasons: [{code, message}]}]
    blocked: Mapped[list] = mapped_column(JSONType, default=list)
    message: Mapped[str | None] = mapped_column(Text)

    dataset: Mapped[Dataset] = relationship(back_populates="ai_runs")


class Recipe(Base):
    """A named list of steps to replay on a later upload (A8). Replaying goes through the
    normal preview -> approve -> apply flow."""

    __tablename__ = "recipes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    steps: Mapped[list] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LLMCall(Base):
    """One provider attempt (A4). Stores sizes and a prompt hash, never the prompt or answer text."""

    __tablename__ = "llm_calls"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    request_id: Mapped[str | None] = mapped_column(String(64))
    prompt_name: Mapped[str] = mapped_column(String(60))
    prompt_version: Mapped[int] = mapped_column(Integer)
    prompt_hash: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20))  # ok | error | invalid_output
    error_kind: Mapped[str | None] = mapped_column(String(20))
    attempt: Mapped[int] = mapped_column(Integer)
    fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    latency_ms: Mapped[int] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    request_chars: Mapped[int] = mapped_column(Integer)
    response_chars: Mapped[int] = mapped_column(Integer, default=0)
