"""Datasets in a workspace: upload, analyse, history, delete (A1).

Every route takes the signed-in user and looks data up through services/ownership.py.
"""

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, UploadFile, status
from sqlalchemy import func, select

from app.api.deps import DbDep, SettingsDep, StorageDep, UserDep
from app.api.routes.analyses import ERROR_RESPONSES
from app.db.models import Dataset
from app.schemas.analysis_config import AnalysisConfig
from app.schemas.common import ErrorResponse
from app.schemas.report import AnalysisReport
from app.schemas.workspace import (
    AnalysisSummary,
    DatasetListResponse,
    DatasetOut,
    DatasetVersionOut,
)
from app.services import datasets as service
from app.services.ownership import (
    default_workspace,
    owned_analysis,
    owned_dataset,
    owned_workspace,
)
from app.services.uploads import (
    detect_format,
    read_upload,
    safe_display_name,
    temporary_upload,
    upload_dir,
)

logger = logging.getLogger("app.datasets")

router = APIRouter(tags=["datasets"])

NOT_FOUND = {404: {"model": ErrorResponse, "description": "Not found, or owned by someone else"}}
GONE = {410: {"model": ErrorResponse, "description": "The working copy has expired or was deleted"}}


def to_out(dataset: Dataset) -> DatasetOut:
    return DatasetOut(
        id=dataset.id,
        workspace_id=dataset.workspace_id,
        file_name=dataset.file_name,
        file_format=dataset.file_format,
        size_bytes=dataset.size_bytes,
        sheet_name=dataset.sheet_name,
        current_version=dataset.current_version,
        status=dataset.status,
        created_at=service.as_utc(dataset.created_at),
        expires_at=service.as_utc(dataset.expires_at),
        versions=[DatasetVersionOut.model_validate(v, from_attributes=True) for v in dataset.versions],
        analyses=[AnalysisSummary.model_validate(a, from_attributes=True) for a in dataset.analyses],
    )


@router.post(
    "/datasets",
    status_code=status.HTTP_201_CREATED,
    response_model=DatasetOut,
    responses={**ERROR_RESPONSES, **NOT_FOUND},
    summary="Upload a file into a workspace (starts a dataset session at version 1)",
)
def upload_dataset(
    user: UserDep,
    db: DbDep,
    storage: StorageDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File(description="A .csv or .xlsx file")],
    workspace_id: Annotated[uuid.UUID | None, Form()] = None,
    sheet_name: Annotated[str | None, Form(description="Excel only; default: first sheet")] = None,
) -> DatasetOut:
    workspace = (
        owned_workspace(db, user, workspace_id) if workspace_id else default_workspace(db, user)
    )
    try:
        file_name = safe_display_name(file.filename)
        file_format = detect_format(file_name, settings.allowed_extensions)
        with temporary_upload(
            file.file,
            suffix=f".{file_format.value}",
            directory=upload_dir(settings),
            max_bytes=settings.max_upload_bytes,
        ) as (path, size):
            parsed = read_upload(
                path,
                file_format=file_format,
                file_name=file_name,
                size_bytes=size,
                config=AnalysisConfig(sheet_name=sheet_name),
                settings=settings,
            )
    finally:
        file.file.close()

    dataset = service.create_dataset(db, storage, workspace, parsed, settings)
    logger.info(
        "Dataset created: %s, %d rows x %d columns",
        file_format.value,
        parsed.info.row_count,
        parsed.info.column_count,
    )
    return to_out(dataset)


@router.get("/datasets", response_model=DatasetListResponse, responses=NOT_FOUND)
def list_datasets(
    user: UserDep,
    db: DbDep,
    workspace_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DatasetListResponse:
    workspace = (
        owned_workspace(db, user, workspace_id) if workspace_id else default_workspace(db, user)
    )
    where = Dataset.workspace_id == workspace.id
    total = db.scalar(select(func.count()).select_from(Dataset).where(where)) or 0
    datasets = db.scalars(
        select(Dataset).where(where).order_by(Dataset.created_at.desc()).limit(limit).offset(offset)
    )
    return DatasetListResponse(items=[to_out(d) for d in datasets], total=total)


@router.get("/datasets/{dataset_id}", response_model=DatasetOut, responses=NOT_FOUND)
def get_dataset(dataset_id: uuid.UUID, user: UserDep, db: DbDep, storage: StorageDep) -> DatasetOut:
    dataset = owned_dataset(db, user, dataset_id)
    if dataset.status == service.ACTIVE:
        try:
            service.ensure_available(db, storage, dataset)
        except Exception:  # just expired: report it as expired, not as an error
            pass
    return to_out(dataset)


@router.post(
    "/datasets/{dataset_id}/analyze",
    status_code=status.HTTP_201_CREATED,
    response_model=AnalysisReport,
    responses={**NOT_FOUND, **GONE},
    summary="Analyse the current version and save the report",
)
def analyze(
    dataset_id: uuid.UUID,
    user: UserDep,
    db: DbDep,
    storage: StorageDep,
    settings: SettingsDep,
    config: AnalysisConfig | None = None,
) -> AnalysisReport:
    dataset = owned_dataset(db, user, dataset_id)
    return service.analyze_dataset(db, storage, dataset, config or AnalysisConfig(), settings)


@router.get(
    "/analyses/{analysis_id}",
    response_model=AnalysisReport,
    responses=NOT_FOUND,
    summary="Reopen a saved report (works after the dataset's files have expired)",
)
def get_analysis(analysis_id: uuid.UUID, user: UserDep, db: DbDep) -> AnalysisReport:
    return AnalysisReport.model_validate(owned_analysis(db, user, analysis_id).report)


@router.delete(
    "/datasets/{dataset_id}",
    response_model=DatasetOut,
    responses=NOT_FOUND,
    summary="Delete the dataset's working copies now (saved reports stay)",
)
def delete_dataset(dataset_id: uuid.UUID, user: UserDep, db: DbDep, storage: StorageDep) -> DatasetOut:
    dataset = owned_dataset(db, user, dataset_id)
    if dataset.status != service.DELETED:
        service.remove_files(db, storage, dataset, service.DELETED)
    return to_out(dataset)
