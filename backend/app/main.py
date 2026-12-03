"""FastAPI entry point. Run with: uvicorn app.main:app --reload"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import setup_logging
from app.core.middleware import (
    REQUEST_ID_HEADER,
    BodySizeLimitMiddleware,
    RequestContextMiddleware,
)
from app.services.uploads import purge_stale_uploads, upload_dir

logger = logging.getLogger("app")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Starting %s v%s (environment=%s, max upload=%s MB, CORS origins=%s)",
            settings.app_name,
            settings.app_version,
            settings.environment,
            settings.max_upload_mb,
            settings.cors_origins,
        )
        removed = purge_stale_uploads(upload_dir(settings))
        if removed:
            logger.warning("Removed %d leftover temporary upload(s)", removed)
        yield
        logger.info("Shutting down")

    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
    app.state.settings = settings  # read by routes through app.api.deps.SettingsDep

    # Middleware added LAST runs FIRST, so a request passes through:
    # CORS -> RequestContext (request id, log) -> BodySizeLimit -> the route.
    # CORS is outermost so that even error responses carry the CORS headers.
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_body_bytes=settings.max_request_bytes,
        limit_mb=settings.max_upload_mb,
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,  # no cookies are used
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],  # lets the frontend read the request id
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
