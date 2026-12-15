"""Zero-friction telemetry ingestion and admin data flywheel endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_admin_user, get_current_user, get_telemetry_service
from app.domain.auth import UserPublic
from app.domain.telemetry import (
    FlywheelHarvestRequest,
    FlywheelHarvestResponse,
    FlywheelOverviewResponse,
    TelemetryBatchRequest,
    TelemetryBatchResponse,
)
from app.services.telemetry_service import TelemetryService

router = APIRouter(tags=["telemetry-flywheel"])


@router.post("/telemetry/events", response_model=TelemetryBatchResponse, status_code=202)
def ingest_telemetry_events(
    req: TelemetryBatchRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: TelemetryService = Depends(get_telemetry_service),
) -> TelemetryBatchResponse:
    accepted = svc.record_events(current_user.id, req.events)
    return TelemetryBatchResponse(accepted=accepted)


@router.get("/admin/flywheel/overview", response_model=FlywheelOverviewResponse)
def get_flywheel_overview(
    days: int = Query(default=30, ge=1, le=365),
    _admin: UserPublic = Depends(get_admin_user),
    svc: TelemetryService = Depends(get_telemetry_service),
) -> FlywheelOverviewResponse:
    return svc.get_flywheel_overview(days=days)


@router.post("/admin/flywheel/harvest", response_model=FlywheelHarvestResponse, status_code=201)
def harvest_flywheel_badcases(
    req: FlywheelHarvestRequest,
    admin: UserPublic = Depends(get_admin_user),
    svc: TelemetryService = Depends(get_telemetry_service),
) -> FlywheelHarvestResponse:
    return svc.harvest_badcases(
        admin_user_id=admin.id,
        message_ids=req.message_ids,
        limit=req.limit,
    )
