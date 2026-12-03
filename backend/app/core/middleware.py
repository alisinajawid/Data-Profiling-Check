"""Request middleware: request id, timing, access log and last-resort error handling."""

import logging
import re
import time
from uuid import uuid4

from fastapi import Request, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import INTERNAL_ERROR_MESSAGE, ErrorCode, error_response
from app.core.logging import request_id_var

logger = logging.getLogger("app.request")

REQUEST_ID_HEADER = "X-Request-ID"
# Accept an id from the caller (e.g. a proxy) only if it looks safe to log.
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming if _SAFE_ID.match(incoming) else uuid4().hex[:16]
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        start = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            # Full traceback goes to the log; the user gets a short message and the id.
            logger.exception("Unhandled error while handling %s %s", request.method, request.url.path)
            response = error_response(
                500, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MESSAGE, request_id=request_id
            )

        duration_ms = round((time.perf_counter() - start) * 1000, 1)
        response.headers[REQUEST_ID_HEADER] = request_id
        # Only the path is logged, never the query string or body (they may contain data).
        logger.info(
            "%s %s -> %s (%.1f ms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        request_id_var.reset(token)
        return response


class BodyTooLargeError(StarletteHTTPException):
    """Raised while the body is still arriving; becomes a 413 file_too_large error."""

    def __init__(self, limit_mb: float) -> None:
        super().__init__(
            status_code=413, detail=f"The file is larger than the {limit_mb:g} MB limit."
        )


class BodySizeLimitMiddleware:
    """Reject request bodies above a limit before they are fully received.

    Without this, FastAPI would read the whole multipart body (even 2 GB) before our
    route could check the file size. Two checks:
    1. the Content-Length header, which browsers and curl send: reject immediately;
    2. a running count of the bytes actually received, for requests without it.
    """

    def __init__(self, app: ASGIApp, max_body_bytes: int, limit_mb: float) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes  # file limit + allowance for form overhead
        self.limit_mb = limit_mb  # the file limit the user sees in messages

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.max_body_bytes:
            error = BodyTooLargeError(self.limit_mb)
            response = error_response(
                413,
                ErrorCode.FILE_TOO_LARGE,
                str(error.detail),
                details={"max_bytes": int(self.limit_mb * 1024 * 1024)},
                request_id=request_id_var.get(),
            )
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body_bytes:
                    raise BodyTooLargeError(self.limit_mb)
            return message

        await self.app(scope, limited_receive, send)
