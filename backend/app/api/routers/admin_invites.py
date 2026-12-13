"""Admin invite code endpoints (FR-01)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_admin_user, get_auth_service
from app.domain.auth import InviteCodeCreateRequest, InviteCodePublic, UserPublic
from app.services.auth_service import AuthService

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/invites", response_model=list[InviteCodePublic])
def list_invites(
    admin_user: UserPublic = Depends(get_admin_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> list[InviteCodePublic]:
    return auth_service.list_invite_codes(admin_user)


@router.post("/invites", response_model=InviteCodePublic, status_code=201)
def create_invite(
    req: InviteCodeCreateRequest,
    admin_user: UserPublic = Depends(get_admin_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> InviteCodePublic:
    return auth_service.create_invite_code(admin_user, req)
