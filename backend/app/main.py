"""FastAPI entry point. Run with: uvicorn app.main:app --reload"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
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
from app.db.session import make_engine, make_session_factory, prepare_database
from app.llm.factory import build_gateway
from app.services.datasets import expire_datasets
from app.services.storage import DatasetStorage
from app.services.uploads import purge_stale_uploads, upload_dir

logger = logging.getLogger("app")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_format)

    engine = make_engine(settings)
    prepare_database(engine)
    session_factory = make_session_factory(engine)
    storage = DatasetStorage(settings.dataset_storage_path)
    gateway, llm_entries = build_gateway(settings, session_factory)

    def run_cleanup() -> None:
        with session_factory() as db:
            expire_datasets(db, storage)

    async def cleanup_loop() -> None:
        while True:
            await asyncio.sleep(settings.cleanup_interval_minutes * 60)
            try:
                await run_in_threadpool(run_cleanup)
            except Exception:
                logger.exception("Dataset cleanup failed; will retry")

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
        logger.info(
            "Database: %s; sign-in: %s; dataset files expire after %s h",
            engine.dialect.name,
            settings.auth_mode,
            settings.dataset_ttl_hours,
        )
        ready = [e.name for e in llm_entries if e.provider is not None]
        logger.info("AI providers in order: %s", ", ".join(ready) or "none (AI off, rule-based only)")
        if settings.auth_mode == "dev":
            logger.warning("AUTH_MODE=dev: no sign-in, every request uses the local dev user")
        removed = purge_stale_uploads(upload_dir(settings))
        if removed:
            logger.warning("Removed %d leftover temporary upload(s)", removed)
        await run_in_threadpool(run_cleanup)
        cleanup = asyncio.create_task(cleanup_loop())
        yield
        cleanup.cancel()
        engine.dispose()
        logger.info("Shutting down")

    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
    app.state.settings = settings  # read by routes through app.api.deps
    app.state.session_factory = session_factory
    app.state.storage = storage
    app.state.gateway = gateway  # the one call path for every AI task (A4)
    app.state.llm_entries = llm_entries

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
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],  # lets the frontend read the request id
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
