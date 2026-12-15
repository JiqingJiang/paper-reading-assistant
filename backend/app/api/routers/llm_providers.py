"""User-level multi-provider LLM configuration endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_current_user, get_db
from app.config import Settings
from app.domain.auth import UserPublic
from app.domain.llm_provider import (
    LLMProviderCreateRequest,
    LLMProviderDiscoverModelsRequest,
    LLMProviderDiscoverModelsResponse,
    LLMProviderPublic,
    LLMProviderTestRequest,
    LLMProviderTestResponse,
    LLMProviderUpdateRequest,
)
from app.services.llm_provider_service import LLMProviderService

router = APIRouter(prefix="/llm-providers", tags=["llm-providers"])


def _get_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> LLMProviderService:
    return LLMProviderService(db, settings)


@router.get("", response_model=list[LLMProviderPublic])
def list_llm_providers(
    current_user: UserPublic = Depends(get_current_user),
    svc: LLMProviderService = Depends(_get_service),
) -> list[LLMProviderPublic]:
    return svc.list_providers(current_user.id)


@router.post("", response_model=LLMProviderPublic, status_code=201)
def create_llm_provider(
    req: LLMProviderCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: LLMProviderService = Depends(_get_service),
) -> LLMProviderPublic:
    return svc.create_provider(current_user.id, req)


@router.post("/discover-models", response_model=LLMProviderDiscoverModelsResponse)
def discover_llm_models(
    req: LLMProviderDiscoverModelsRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: LLMProviderService = Depends(_get_service),
) -> LLMProviderDiscoverModelsResponse:
    return svc.discover_models(current_user.id, req)


@router.patch("/{provider_id}", response_model=LLMProviderPublic)
def update_llm_provider(
    provider_id: str,
    req: LLMProviderUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: LLMProviderService = Depends(_get_service),
) -> LLMProviderPublic:
    return svc.update_provider(current_user.id, provider_id, req)


@router.delete("/{provider_id}", status_code=204)
def delete_llm_provider(
    provider_id: str,
    current_user: UserPublic = Depends(get_current_user),
    svc: LLMProviderService = Depends(_get_service),
) -> None:
    svc.delete_provider(current_user.id, provider_id)


@router.post("/{provider_id}/default", response_model=LLMProviderPublic)
def set_default_llm_provider(
    provider_id: str,
    current_user: UserPublic = Depends(get_current_user),
    svc: LLMProviderService = Depends(_get_service),
) -> LLMProviderPublic:
    return svc.set_default(current_user.id, provider_id)


@router.post("/{provider_id}/test", response_model=LLMProviderTestResponse)
def test_llm_provider(
    provider_id: str,
    req: LLMProviderTestRequest | None = None,
    current_user: UserPublic = Depends(get_current_user),
    svc: LLMProviderService = Depends(_get_service),
) -> LLMProviderTestResponse:
    return svc.test_provider(
        current_user.id, provider_id, model=req.model if req is not None else None
    )
