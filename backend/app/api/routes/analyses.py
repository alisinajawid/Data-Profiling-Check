"""POST /api/analyses – upload a file and get its analysis report (Phase 3)."""

import logging
import time
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile, status

from app.api.deps import SettingsDep
from app.schemas.common import ErrorResponse
from app.schemas.report import AnalysisReport
from app.services.analysis import build_report
from app.services.uploads import (
    detect_format,
    parse_config,
    read_upload,
    safe_display_name,
    temporary_upload,
    upload_dir,
)

logger = logging.getLogger("app.analyses")

router = APIRouter(tags=["analyses"])

ERROR_RESPONSES = {
    code: {"model": ErrorResponse, "description": text}
    for code, text in {
        400: "Invalid settings, or the file has no data (invalid_config, empty_file)",
        413: "The file is too large (file_too_large)",
        415: "Not a .csv or .xlsx file, or the content does not match (unsupported_file_type)",
        422: "The file cannot be parsed, or a form field is missing (unreadable_file, validation_error)",
    }.items()
}


# A plain `def` (not `async def`): FastAPI runs it in a worker thread, so reading a
# large file with pandas does not block other requests.
@router.post(
    "/analyses",
    status_code=status.HTTP_201_CREATED,
    response_model=AnalysisReport,
    responses=ERROR_RESPONSES,
    summary="Upload a CSV or Excel file and analyse it",
)
def create_analysis(
    settings: SettingsDep,
    file: Annotated[UploadFile, File(description="A .csv or .xlsx file")],
    config: Annotated[
        str | None, Form(description="Optional AnalysisConfig as a JSON string")
    ] = None,
) -> AnalysisReport:
    started = time.perf_counter()
    try:
        analysis_config = parse_config(config)
        file_name = safe_display_name(file.filename)
        file_format = detect_format(file_name, settings.allowed_extensions)

        with temporary_upload(
            file.file,
            suffix=f".{file_format.value}",
            directory=upload_dir(settings),
            max_bytes=settings.max_upload_bytes,
        ) as (path, size):
            dataset = read_upload(
                path,
                file_format=file_format,
                file_name=file_name,
                size_bytes=size,
                config=analysis_config,
                settings=settings,
            )
            report = build_report(dataset, analysis_config, started, settings)
        # The temp file is deleted here, before the response is sent.
    finally:
        file.file.close()  # also release FastAPI's own spooled copy of the upload

    # File names can contain personal information, so only the shape is logged.
    logger.info(
        "Analysed %s file: %d rows x %d columns, %d bytes",
        file_format.value,
        report.dataset.row_count,
        report.dataset.column_count,
        report.dataset.size_bytes,
    )
    return report
