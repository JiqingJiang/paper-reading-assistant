"""Research methodology playbooks CRUD endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_user, get_methodology_service
from app.domain.auth import UserPublic
from app.domain.methodology import (
    MethodologyCreateRequest,
    MethodologyPublic,
    MethodologyUpdateRequest,
)
from app.services.methodology_service import MethodologyService

router = APIRouter(prefix="/methodologies", tags=["methodologies"])


@router.get("", response_model=list[MethodologyPublic])
def list_methodologies(
    scope: str = Query(default="all", pattern="^(all|paper|multi)$"),
    current_user: UserPublic = Depends(get_current_user),
    svc: MethodologyService = Depends(get_methodology_service),
) -> list[MethodologyPublic]:
    return svc.list_methodologies(current_user.id, scope=scope)


@router.post("", response_model=MethodologyPublic, status_code=201)
def create_methodology(
    req: MethodologyCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: MethodologyService = Depends(get_methodology_service),
) -> MethodologyPublic:
    return svc.create_methodology(current_user.id, req)


@router.patch("/{methodology_id}", response_model=MethodologyPublic)
def update_methodology(
    methodology_id: str,
    req: MethodologyUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: MethodologyService = Depends(get_methodology_service),
) -> MethodologyPublic:
    return svc.update_methodology(current_user.id, methodology_id, req)


@router.delete("/{methodology_id}", status_code=204)
def delete_methodology(
    methodology_id: str,
    current_user: UserPublic = Depends(get_current_user),
    svc: MethodologyService = Depends(get_methodology_service),
) -> None:
    svc.delete_methodology(current_user.id, methodology_id)


@router.post("/restore-defaults", response_model=list[MethodologyPublic])
def restore_default_methodologies(
    current_user: UserPublic = Depends(get_current_user),
    svc: MethodologyService = Depends(get_methodology_service),
) -> list[MethodologyPublic]:
    return svc.restore_defaults(current_user.id)
