"""FastAPI application entry point with unified error handling and embedded worker hook."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routers import (
    admin_evals,
    admin_invites,
    auth,
    chat,
    collections,
    llm_providers,
    methodologies,
    papers,
    system,
    telemetry,
    workflows,
)
from app.config import Settings, get_settings
from app.db.base import new_uuid7
from app.db.session import get_session_factory, init_db_engine
from app.domain.common import AppError
from app.workers.main import WorkerRunner

structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ]
)

logger = structlog.get_logger(__name__)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        init_db_engine(settings)
        worker: WorkerRunner | None = None
        if settings.app_embedded_worker and settings.app_env != "test":
            worker = WorkerRunner(get_session_factory(), settings)
            worker.start_background()
        try:
            yield
        finally:
            if worker is not None:
                worker.stop()

    app = FastAPI(
        title="PaperLens API",
        version=settings.app_version,
        lifespan=lifespan,
    )

    if settings.app_env != "prod":
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        req_id = request.headers.get("X-Request-Id") or new_uuid7()
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=req_id)
        response = await call_next(request)
        response.headers["X-Request-Id"] = req_id
        return response

    @app.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "请求参数校验失败。",
                    "details": {"errors": exc.errors()},
                }
            },
        )

    app.include_router(system.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
    app.include_router(admin_invites.router, prefix="/api")
    app.include_router(papers.router, prefix="/api")
    app.include_router(collections.router, prefix="/api")
    app.include_router(chat.router, prefix="/api")
    app.include_router(methodologies.router, prefix="/api")
    app.include_router(llm_providers.router, prefix="/api")
    app.include_router(workflows.router, prefix="/api")
    app.include_router(admin_evals.router, prefix="/api")
    app.include_router(telemetry.router, prefix="/api")
    return app


app = create_app()
