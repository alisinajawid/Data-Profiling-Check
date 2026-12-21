"""Cleaning steps: list operations, preview, apply, history, rows (A2).

The flow is preview -> the user approves -> apply. See services/cleaning.py for
the rules (version check, preview_id, confirmation of data removal).
"""

import re
import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Query, Response, status

from app.api.deps import DbDep, StorageDep, UserDep
from app.api.routes.datasets import GONE, NOT_FOUND, to_out
from app.schemas.common import ErrorResponse
from app.schemas.transforms import (
    ApplyRequest,
    ApplyResult,
    DatasetHistory,
    OperationInfo,
    PreviewRequest,
    RowsPage,
    TransformPreview,
)
from app.schemas.workspace import DatasetVersionOut
from app.services import cleaning, export
from app.services.ownership import owned_dataset
from app.services.transforms import REGISTRY

router = APIRouter(tags=["cleaning"])

STEP_ERRORS = {
    409: {"model": ErrorResponse, "description": "version_conflict or preview_mismatch: preview again"},
    422: {"model": ErrorResponse, "description": "invalid_step (e.g. unknown column) or nothing_to_apply"},
}


@router.get("/operations", response_model=list[OperationInfo], summary="The cleaning operations")
def list_operations() -> list[OperationInfo]:
    """Each operation with its parameter schema (the same schema the AI planner will follow)."""
    return [
        OperationInfo(
            name=op.name,
            label=op.label,
            description=(op.model.__doc__ or "").strip(),
            removes_data=op.removes_data,  # type: ignore[arg-type]
            parameters_schema=op.model.model_json_schema(),
        )
        for op in REGISTRY.values()
    ]


@router.post(
    "/datasets/{dataset_id}/preview",
    response_model=TransformPreview,
    responses={**NOT_FOUND, **GONE, **STEP_ERRORS},
    summary="Preview steps on the current version (nothing is saved)",
)
def preview(
    dataset_id: uuid.UUID, body: PreviewRequest, user: UserDep, db: DbDep, storage: StorageDep
) -> TransformPreview:
    dataset = owned_dataset(db, user, dataset_id)
    return cleaning.preview_steps(db, storage, dataset, body)


@router.post(
    "/datasets/{dataset_id}/apply",
    status_code=status.HTTP_201_CREATED,
    response_model=ApplyResult,
    responses={
        **NOT_FOUND,
        **GONE,
        **STEP_ERRORS,
        400: {"model": ErrorResponse, "description": "confirmation_required: a step removes data"},
    },
    summary="Apply previewed, approved steps; each creates a new version",
)
def apply(
    dataset_id: uuid.UUID, body: ApplyRequest, user: UserDep, db: DbDep, storage: StorageDep
) -> ApplyResult:
    dataset = owned_dataset(db, user, dataset_id)
    steps = cleaning.apply_steps(db, storage, dataset, body, user)
    return ApplyResult(dataset=to_out(dataset), steps=[cleaning.to_step_out(s) for s in steps])


@router.get(
    "/datasets/{dataset_id}/history",
    response_model=DatasetHistory,
    responses=NOT_FOUND,
    summary="Versions and applied steps (kept after the files expire)",
)
def history(dataset_id: uuid.UUID, user: UserDep, db: DbDep) -> DatasetHistory:
    dataset = owned_dataset(db, user, dataset_id)
    return DatasetHistory(
        dataset_id=dataset.id,
        file_name=dataset.file_name,
        status=dataset.status,
        current_version=dataset.current_version,
        versions=[DatasetVersionOut.model_validate(v, from_attributes=True) for v in dataset.versions],
        steps=[cleaning.to_step_out(s) for s in dataset.steps],
    )


@router.get(
    "/datasets/{dataset_id}/rows",
    response_model=RowsPage,
    responses={**NOT_FOUND, **GONE},
    summary="A page of rows of a version (default: the current one)",
)
def rows(
    dataset_id: uuid.UUID,
    user: UserDep,
    db: DbDep,
    storage: StorageDep,
    version: Annotated[int | None, Query(ge=1)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=cleaning.MAX_PAGE_ROWS)] = 20,
) -> RowsPage:
    dataset = owned_dataset(db, user, dataset_id)
    return cleaning.rows_page(db, storage, dataset, version, offset, limit)


EXPORTS = {
    "csv": ("text/csv; charset=utf-8", export.to_csv),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", export.to_xlsx),
}


@router.get(
    "/datasets/{dataset_id}/export",
    response_class=Response,
    responses={**NOT_FOUND, **GONE},
    summary="Download a version as CSV or XLSX (default: the current one)",
)
def download(
    dataset_id: uuid.UUID,
    user: UserDep,
    db: DbDep,
    storage: StorageDep,
    version: Annotated[int | None, Query(ge=1)] = None,
    format: Literal["csv", "xlsx"] = "csv",
) -> Response:
    dataset = owned_dataset(db, user, dataset_id)
    number, frame = cleaning.load_version(db, storage, dataset, version)
    media_type, write = EXPORTS[format]
    stem = dataset.file_name.rsplit(".", 1)[0]
    name = f"{stem}_v{number}.{format}"
    plain = re.sub(r"[^A-Za-z0-9._ -]", "_", name)
    return Response(
        write(frame),
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"},
    )
