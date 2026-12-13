"""Admin & Evaluation Workbench routers (FR-30, FR-31, FR-32)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import get_admin_eval_service, get_admin_user
from app.domain.auth import UserPublic
from app.services.admin_service import AdminEvalService

router = APIRouter(tags=["admin-evals"])


class AdminUserUpdateRequest(BaseModel):
    is_active: bool | None = None
    daily_quota_override: int | None = None


class ModelTestRequest(BaseModel):
    base_url: str
    api_key: str = ""
    model: str


class EvalRunCreateRequest(BaseModel):
    dataset: str = "smoke20"
    name: str = "web-run"
    config: dict[str, Any] = Field(default_factory=dict)


@router.get("/admin/users", response_model=list[UserPublic])
def list_users(
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> list[UserPublic]:
    return svc.list_users()


@router.patch("/admin/users/{user_id}", response_model=UserPublic)
def update_user(
    user_id: str,
    req: AdminUserUpdateRequest,
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> UserPublic:
    return svc.update_user(
        user_id, is_active=req.is_active, daily_quota_override=req.daily_quota_override
    )


@router.get("/admin/usage")
def get_usage(
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> list[dict[str, Any]]:
    return svc.get_usage()


@router.get("/admin/model-settings")
def get_model_settings(
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> dict[str, Any]:
    return svc.get_model_settings()


@router.put("/admin/model-settings")
def put_model_settings(
    payload: dict[str, Any],
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> dict[str, Any]:
    return svc.save_model_settings(payload)


@router.post("/admin/model-settings/test")
def test_model_settings(
    req: ModelTestRequest,
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> dict[str, Any]:
    return svc.test_model_connection(base_url=req.base_url, api_key=req.api_key, model=req.model)


@router.get("/admin/traces/{message_id}")
def get_trace(
    message_id: str,
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> dict[str, Any]:
    return svc.get_trace_metadata(message_id)


@router.get("/evals/datasets")
def list_eval_datasets(
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> list[dict[str, Any]]:
    return svc.list_datasets()


@router.get("/evals/runs")
def list_eval_runs(
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> list[dict[str, Any]]:
    return svc.list_runs()


@router.post("/evals/runs", status_code=201)
def create_eval_run(
    req: EvalRunCreateRequest,
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> dict[str, Any]:
    return svc.trigger_run(dataset=req.dataset, name=req.name, config_overrides=req.config)


@router.get("/evals/runs/{run_id}/items")
def list_eval_run_items(
    run_id: str,
    _admin: UserPublic = Depends(get_admin_user),
    svc: AdminEvalService = Depends(get_admin_eval_service),
) -> list[dict[str, Any]]:
    return svc.list_run_items(run_id)
