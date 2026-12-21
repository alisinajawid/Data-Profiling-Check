"""Dataset sessions, versions and saved analyses (A1).

A dataset is a session over an uploaded file:
- version 1 is the parsed upload (the raw file itself is still deleted right away);
- later versions will come from approved cleaning steps (A2), each pointing to its parent;
- the working copies expire after DATASET_TTL_HOURS or when the user deletes them;
- saved analyses (reports) stay after the files are gone.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.db.models import Analysis, Dataset, DatasetVersion, Workspace
from app.schemas.analysis_config import AnalysisConfig
from app.schemas.dataset import DatasetInfo, FileFormat
from app.schemas.report import AnalysisReport
from app.services.analysis import build_report
from app.services.storage import DatasetStorage
from app.services.uploads import ParsedDataset

logger = logging.getLogger("app.datasets")

ACTIVE, EXPIRED, DELETED = "active", "expired", "deleted"


def as_utc(moment: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as the UTC they were stored as."""
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def create_dataset(
    db: Session,
    storage: DatasetStorage,
    workspace: Workspace,
    parsed: ParsedDataset,
    settings: Settings,
) -> Dataset:
    now = datetime.now(timezone.utc)
    dataset = Dataset(
        id=uuid.uuid4(),
        workspace_id=workspace.id,
        file_name=parsed.info.file_name,
        file_format=parsed.info.file_format.value,
        size_bytes=parsed.info.size_bytes,
        sheet_name=parsed.info.sheet_name,
        current_version=1,
        status=ACTIVE,
        created_at=now,
        expires_at=now + timedelta(hours=settings.dataset_ttl_hours),
    )
    key = storage.key(dataset.id, 1)
    storage.save(key, parsed.frame)
    dataset.versions.append(
        DatasetVersion(
            number=1,
            parent_number=None,
            created_by="upload",
            row_count=parsed.info.row_count,
            column_count=parsed.info.column_count,
            columns=parsed.info.columns,
            storage_key=key,
            created_at=now,
        )
    )
    db.add(dataset)
    try:
        db.commit()
    except Exception:
        storage.delete_dataset(dataset.id)  # no orphan files when the database write fails
        raise
    return dataset


def current_version(dataset: Dataset) -> DatasetVersion:
    return next(v for v in dataset.versions if v.number == dataset.current_version)


def remove_files(db: Session, storage: DatasetStorage, dataset: Dataset, status: str) -> None:
    storage.delete_dataset(dataset.id)
    dataset.status = status
    db.commit()


def ensure_available(db: Session, storage: DatasetStorage, dataset: Dataset) -> None:
    """Expire on access too, so a dataset is never used past its time between cleanups."""
    if dataset.status == ACTIVE and as_utc(dataset.expires_at) <= datetime.now(timezone.utc):
        remove_files(db, storage, dataset, EXPIRED)
    if dataset.status != ACTIVE:
        raise AppError(
            ErrorCode.DATASET_EXPIRED,
            "This dataset's working copy has been removed "
            f"({dataset.status}). Upload the file again to continue; saved reports are still available.",
            details={"status": dataset.status},
        )


def analyze_dataset(
    db: Session,
    storage: DatasetStorage,
    dataset: Dataset,
    config: AnalysisConfig,
    settings: Settings,
) -> AnalysisReport:
    started = time.perf_counter()
    ensure_available(db, storage, dataset)
    version = current_version(dataset)
    frame = storage.load(version.storage_key)
    info = DatasetInfo(
        file_name=dataset.file_name,
        file_format=FileFormat(dataset.file_format),
        size_bytes=dataset.size_bytes,
        sheet_name=dataset.sheet_name,
        row_count=version.row_count,
        column_count=version.column_count,
        columns=list(version.columns),
    )
    report = build_report(ParsedDataset(frame=frame, info=info), config, started, settings)
    db.add(
        Analysis(
            id=report.report_id,
            dataset_id=dataset.id,
            version_number=version.number,
            config=config.model_dump(mode="json"),
            report=report.model_dump(mode="json"),
            checks_failed=report.summary.checks_failed,
            quality_issue_count=report.summary.quality_issue_count,
            anomaly_flag_count=report.summary.anomaly_flag_count,
            processing_time_ms=report.processing_time_ms,
            created_at=report.created_at,
        )
    )
    db.commit()
    return report


def expire_datasets(db: Session, storage: DatasetStorage, now: datetime | None = None) -> int:
    """Remove the files of every active dataset past its expiry time."""
    now = now or datetime.now(timezone.utc)
    active = db.scalars(select(Dataset).where(Dataset.status == ACTIVE))
    expired = 0
    for dataset in active:
        if as_utc(dataset.expires_at) <= now:
            remove_files(db, storage, dataset, EXPIRED)
            expired += 1
    if expired:
        logger.info("Removed the files of %d expired dataset(s)", expired)
    return expired
