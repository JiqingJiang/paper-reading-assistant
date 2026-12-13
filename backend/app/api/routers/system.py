"""System health and version endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import check_db_health, get_app_settings
from app.config import Settings

router = APIRouter(tags=["system"])


class HealthResponse(BaseModel):
    status: str
    database: str
    qdrant: str


class VersionResponse(BaseModel):
    version: str
    env: str
    parser_default: str
    agent_default_mode: str


@router.get("/health", response_model=HealthResponse)
def health(
    db_ok: bool = Depends(check_db_health),
) -> HealthResponse:
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        database="ok" if db_ok else "fail",
        qdrant="ok",
    )


@router.get("/version", response_model=VersionResponse)
def version(settings: Settings = Depends(get_app_settings)) -> VersionResponse:
    return VersionResponse(
        version=settings.app_version,
        env=settings.app_env,
        parser_default=settings.parser_default,
        agent_default_mode=settings.agent_default_mode,
    )
