"""Preview and apply cleaning steps on a dataset session (A2).

The rules that make a change safe:

1. Steps are planned for one version. Preview and apply both refuse with 409
   version_conflict unless that version is still the dataset's current one, so an
   outdated preview can never be applied.
2. The preview returns a preview_id: a fingerprint of (dataset, version, exact
   steps). Apply recomputes it and refuses with 409 preview_mismatch if the steps
   differ from what was previewed.
3. A step that removes rows, columns or values needs confirm_data_removal=true.
4. Nothing is overwritten: every step writes a NEW version (its own Parquet file)
   whose parent is the version before it. Version 1, the upload, is never changed.
5. All steps of one request are saved together or not at all. Two requests racing
   for the same version are stopped by a row lock (PostgreSQL) and, as a backstop,
   by the unique (dataset, version number) constraint.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser
from app.core.errors import AppError, ErrorCode
from app.db.models import Dataset, DatasetVersion, Recommendation, TransformationStep
from app.schemas.common import CellValue
from app.schemas.transforms import (
    ApplyRequest,
    PreviewRequest,
    RowsPage,
    StepOut,
    StepPreview,
    TransformPreview,
)
from app.services.datasets import as_utc, current_version, ensure_available
from app.services.storage import DatasetStorage
from app.services.transforms import clean_cell, preview_id, run_steps, step_parameters

logger = logging.getLogger("app.cleaning")

MAX_PAGE_ROWS = 100


def check_version(dataset: Dataset, version: int) -> None:
    if version != dataset.current_version:
        raise AppError(
            ErrorCode.VERSION_CONFLICT,
            f"The data has changed: you planned these steps for version {version}, but the "
            f"current version is {dataset.current_version}. Preview the steps again.",
            details={"your_version": version, "current_version": dataset.current_version},
        )


def load_current(storage: DatasetStorage, dataset: Dataset) -> pd.DataFrame:
    return storage.load(current_version(dataset).storage_key)


def build_preview(dataset: Dataset, request: PreviewRequest, results: list[StepPreview]) -> TransformPreview:
    return TransformPreview(
        dataset_id=dataset.id,
        version=request.version,
        result_version=request.version + len(results),
        preview_id=preview_id(dataset.id, request.version, request.steps),
        removes_data=any(step.removes_data for step in results),
        changes_anything=any(step.changes_anything for step in results),
        steps=results,
    )


def preview_steps(
    db: Session, storage: DatasetStorage, dataset: Dataset, request: PreviewRequest
) -> TransformPreview:
    ensure_available(db, storage, dataset)
    check_version(dataset, request.version)
    frame = load_current(storage, dataset)
    results = [preview for preview, _ in run_steps(frame, request.steps)]
    return build_preview(dataset, request, results)


def check_recommendation(dataset: Dataset, request: ApplyRequest) -> Recommendation | None:
    """When the request says it comes from a recommendation, make sure it really does.

    The recommendation must belong to this dataset, still be pending, have been made for
    the version being cleaned, and the steps must be exactly its steps (or the chosen
    alternative's): a recommendation cannot be used to approve different steps.
    """
    if request.recommendation_id is None:
        if request.alternative_index is not None:
            raise AppError(ErrorCode.RECOMMENDATION_MISMATCH, "alternative_index needs a recommendation_id.")
        return None
    recommendation = next((r for r in dataset.recommendations if r.id == request.recommendation_id), None)
    if recommendation is None:
        raise AppError(ErrorCode.NOT_FOUND, "The recommendation was not found.")
    if recommendation.decision != "pending":
        raise AppError(
            ErrorCode.RECOMMENDATION_CLOSED,
            f"This recommendation was already {recommendation.decision}.",
            details={"decision": recommendation.decision},
        )
    if recommendation.version_number != request.version:
        raise AppError(
            ErrorCode.RECOMMENDATION_MISMATCH,
            f"This recommendation was made for version {recommendation.version_number}. "
            "Generate recommendations for the current version.",
        )
    if request.alternative_index is None:
        expected = recommendation.steps
    else:
        alternatives = recommendation.alternatives
        if request.alternative_index >= len(alternatives):
            raise AppError(ErrorCode.RECOMMENDATION_MISMATCH, "That alternative does not exist.")
        expected = alternatives[request.alternative_index]["steps"]
    sent = [step.model_dump(mode="json") for step in request.steps]
    if not expected or sent != expected:
        raise AppError(
            ErrorCode.RECOMMENDATION_MISMATCH,
            "These steps are not the steps of that recommendation.",
        )
    return recommendation


def apply_steps(
    db: Session,
    storage: DatasetStorage,
    dataset: Dataset,
    request: ApplyRequest,
    user: CurrentUser,
) -> list[TransformationStep]:
    ensure_available(db, storage, dataset)
    db.refresh(dataset, with_for_update=True)  # PostgreSQL: one apply per dataset at a time
    check_version(dataset, request.version)
    if request.preview_id != preview_id(dataset.id, request.version, request.steps):
        raise AppError(
            ErrorCode.PREVIEW_MISMATCH,
            "These steps are not the ones that were previewed. Preview them again before applying.",
        )

    recommendation = check_recommendation(dataset, request)
    runs = list(run_steps(load_current(storage, dataset), request.steps))
    preview = build_preview(dataset, request, [p for p, _ in runs])
    if not preview.changes_anything:
        raise AppError(ErrorCode.NOTHING_TO_APPLY, "These steps would not change anything.")
    if preview.removes_data and not request.confirm_data_removal:
        removing = [p.label for p in preview.steps if p.removes_data]
        raise AppError(
            ErrorCode.CONFIRMATION_REQUIRED,
            "Some steps remove data (" + ", ".join(removing) + "). Confirm the removal to apply them.",
            details={"steps": [p.index for p in preview.steps if p.removes_data]},
        )

    now = datetime.now(timezone.utc)
    saved: list[str] = []
    created: list[TransformationStep] = []
    number = dataset.current_version
    try:
        for (result, frame), step in zip(runs, request.steps, strict=True):
            new = number + 1
            key = storage.key(dataset.id, new, uuid.uuid4().hex[:8])
            storage.save(key, frame)
            saved.append(key)
            dataset.versions.append(
                DatasetVersion(
                    number=new,
                    parent_number=number,
                    created_by=result.operation,
                    row_count=result.rows_after,
                    column_count=len(result.columns_after),
                    columns=result.columns_after,
                    storage_key=key,
                    created_at=now,
                )
            )
            row = TransformationStep(
                from_version=number,
                to_version=new,
                operation=result.operation,
                parameters=step_parameters(step),
                summary=result.summary,
                removes_data=result.removes_data,
                rows_before=result.rows_before,
                rows_after=result.rows_after,
                cells_changed=result.cells_changed,
                source=recommendation.source if recommendation else "user",
                recommendation_id=recommendation.id if recommendation else None,
                approved_by=user.id,
                approved_at=now,
            )
            dataset.steps.append(row)
            created.append(row)
            number = new
        dataset.current_version = number
        if recommendation is not None:
            recommendation.decision = "accepted"
            recommendation.decided_at = now
        db.commit()
    except IntegrityError as exc:  # another request created this version first
        db.rollback()
        for key in saved:
            storage.delete(key)
        raise AppError(
            ErrorCode.VERSION_CONFLICT,
            "Someone changed this dataset at the same moment. Preview the steps again.",
        ) from exc
    except Exception:
        db.rollback()
        for key in saved:
            storage.delete(key)
        raise
    logger.info(
        "Applied %d step(s): version %d -> %d", len(created), request.version, dataset.current_version
    )
    return created


def to_step_out(step: TransformationStep) -> StepOut:
    return StepOut(
        id=step.id,
        dataset_id=step.dataset_id,
        from_version=step.from_version,
        to_version=step.to_version,
        operation=step.operation,
        parameters=dict(step.parameters),
        summary=step.summary,
        removes_data=step.removes_data,
        rows_before=step.rows_before,
        rows_after=step.rows_after,
        cells_changed=step.cells_changed,
        source=step.source,
        recommendation_id=step.recommendation_id,
        approved_by=step.approved_by,
        approved_at=as_utc(step.approved_at),
    )


def load_version(
    db: Session, storage: DatasetStorage, dataset: Dataset, version: int | None
) -> tuple[int, pd.DataFrame]:
    """A stored version's number and data (default: the current one)."""
    ensure_available(db, storage, dataset)
    number = version or dataset.current_version
    match = next((v for v in dataset.versions if v.number == number), None)
    if match is None:
        raise AppError(ErrorCode.NOT_FOUND, f"Version {number} does not exist.")
    return number, storage.load(match.storage_key)


def rows_page(
    db: Session,
    storage: DatasetStorage,
    dataset: Dataset,
    version: int | None,
    offset: int,
    limit: int,
) -> RowsPage:
    """A page of rows of any stored version (the original upload included)."""
    number, frame = load_version(db, storage, dataset, version)
    page = frame.iloc[offset : offset + min(limit, MAX_PAGE_ROWS)]
    rows: list[dict[str, CellValue]] = []
    for index, record in zip(page.index, page.to_dict(orient="records"), strict=True):
        row: dict[str, CellValue] = {"_row": int(index) + 1}
        row.update({str(k): clean_cell(v) for k, v in record.items()})
        rows.append(row)
    return RowsPage(
        version=number,
        columns=[str(c) for c in frame.columns],
        total_rows=int(frame.shape[0]),
        offset=offset,
        rows=rows,
    )
