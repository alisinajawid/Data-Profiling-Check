"""One error format for the whole API: {"error": {code, message, details, request_id}}.

- Raise AppError (or a subclass) for expected problems, e.g. a file that is too large.
- FastAPI's own errors (404, 405, invalid parameters) are converted to the same shape.
- Unexpected exceptions become a generic 500; the details go to the log, not the user.
"""

import logging
from enum import Enum
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_var
from app.schemas.common import ErrorBody, ErrorResponse

logger = logging.getLogger("app.errors")


class ErrorCode(str, Enum):
    INVALID_CONFIG = "invalid_config"
    EMPTY_FILE = "empty_file"
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    FILE_TOO_LARGE = "file_too_large"
    UNSUPPORTED_FILE_TYPE = "unsupported_file_type"
    UNREADABLE_FILE = "unreadable_file"
    VALIDATION_ERROR = "validation_error"
    HTTP_ERROR = "http_error"
    INTERNAL_ERROR = "internal_error"
    NOT_AUTHENTICATED = "not_authenticated"
    DATASET_EXPIRED = "dataset_expired"
    AUTH_UNAVAILABLE = "auth_unavailable"
    INVALID_STEP = "invalid_step"
    VERSION_CONFLICT = "version_conflict"
    PREVIEW_MISMATCH = "preview_mismatch"
    CONFIRMATION_REQUIRED = "confirmation_required"
    NOTHING_TO_APPLY = "nothing_to_apply"
    ANALYSIS_REQUIRED = "analysis_required"
    RECOMMENDATION_MISMATCH = "recommendation_mismatch"
    RECOMMENDATION_CLOSED = "recommendation_closed"
    AI_UNAVAILABLE = "ai_unavailable"
    AI_LIMIT_REACHED = "ai_limit_reached"


# Default HTTP status for each code, so callers rarely need to pass one.
DEFAULT_STATUS: dict[ErrorCode, int] = {
    ErrorCode.INVALID_CONFIG: status.HTTP_400_BAD_REQUEST,
    ErrorCode.EMPTY_FILE: status.HTTP_400_BAD_REQUEST,
    ErrorCode.NOT_FOUND: status.HTTP_404_NOT_FOUND,
    ErrorCode.METHOD_NOT_ALLOWED: status.HTTP_405_METHOD_NOT_ALLOWED,
    ErrorCode.FILE_TOO_LARGE: status.HTTP_413_CONTENT_TOO_LARGE,
    ErrorCode.UNSUPPORTED_FILE_TYPE: status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    ErrorCode.UNREADABLE_FILE: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ErrorCode.VALIDATION_ERROR: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ErrorCode.HTTP_ERROR: status.HTTP_400_BAD_REQUEST,
    ErrorCode.INTERNAL_ERROR: status.HTTP_500_INTERNAL_SERVER_ERROR,
    ErrorCode.NOT_AUTHENTICATED: status.HTTP_401_UNAUTHORIZED,
    ErrorCode.DATASET_EXPIRED: status.HTTP_410_GONE,
    ErrorCode.AUTH_UNAVAILABLE: status.HTTP_503_SERVICE_UNAVAILABLE,
    ErrorCode.INVALID_STEP: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ErrorCode.VERSION_CONFLICT: status.HTTP_409_CONFLICT,
    ErrorCode.PREVIEW_MISMATCH: status.HTTP_409_CONFLICT,
    ErrorCode.CONFIRMATION_REQUIRED: status.HTTP_400_BAD_REQUEST,
    ErrorCode.NOTHING_TO_APPLY: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ErrorCode.ANALYSIS_REQUIRED: status.HTTP_409_CONFLICT,
    ErrorCode.RECOMMENDATION_MISMATCH: status.HTTP_409_CONFLICT,
    ErrorCode.RECOMMENDATION_CLOSED: status.HTTP_409_CONFLICT,
    ErrorCode.AI_UNAVAILABLE: status.HTTP_503_SERVICE_UNAVAILABLE,
    ErrorCode.AI_LIMIT_REACHED: status.HTTP_429_TOO_MANY_REQUESTS,
}

INTERNAL_ERROR_MESSAGE = (
    "Something went wrong on the server. Please try again; if it keeps happening, "
    "share the request ID."
)


class AppError(Exception):
    """An expected error with a message that is safe to show to the user."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        status_code: int | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code or DEFAULT_STATUS[code]
        self.details = details


def current_request_id(request: Request | None = None) -> str | None:
    if request is not None and getattr(request.state, "request_id", None):
        return request.state.request_id
    value = request_id_var.get()
    return None if value == "-" else value


def error_response(
    status_code: int,
    code: ErrorCode | str,
    message: str,
    *,
    details: Any = None,
    request_id: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(
            code=code.value if isinstance(code, ErrorCode) else code,
            message=message,
            details=details,
            request_id=request_id,
        )
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"), headers=headers)


async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    logger.warning("%s: %s", exc.code.value, exc.message)
    return error_response(
        exc.status_code, exc.code, exc.message, details=exc.details, request_id=current_request_id(request)
    )


async def _handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    if exc.status_code == status.HTTP_404_NOT_FOUND:
        code, message = ErrorCode.NOT_FOUND, "The requested resource was not found."
    elif exc.status_code == status.HTTP_405_METHOD_NOT_ALLOWED:
        code, message = ErrorCode.METHOD_NOT_ALLOWED, "This method is not allowed for this URL."
    elif exc.status_code == status.HTTP_413_CONTENT_TOO_LARGE:
        code, message = ErrorCode.FILE_TOO_LARGE, "The upload is too large."
    else:
        code, message = ErrorCode.HTTP_ERROR, str(exc.detail)
    # A route may pass a more specific message, e.g. HTTPException(404, "Report not found").
    if isinstance(exc.detail, str) and exc.detail not in ("Not Found", "Method Not Allowed"):
        message = exc.detail
    return error_response(
        exc.status_code, code, message, request_id=current_request_id(request), headers=exc.headers
    )


async def _handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Report where and why, but not the submitted input (it could contain user data).
    details = [
        {"location": [str(part) for part in err["loc"]], "message": err["msg"], "type": err["type"]}
        for err in exc.errors()
    ]
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        ErrorCode.VALIDATION_ERROR,
        "Some request fields are missing or invalid.",
        details=details,
        request_id=current_request_id(request),
    )


async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    # Safety net; normally the request middleware catches these first.
    logger.exception("Unhandled error")
    return error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        ErrorCode.INTERNAL_ERROR,
        INTERNAL_ERROR_MESSAGE,
        request_id=current_request_id(request),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(Exception, _handle_unexpected)
