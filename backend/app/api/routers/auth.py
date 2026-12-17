"""Authentication endpoints (FR-01)."""

from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, Response

from app.api.deps import get_app_settings, get_auth_service, get_current_user
from app.config import Settings
from app.domain.auth import (
    AuthConfigPublic,
    AuthTokenResponse,
    LoginRequest,
    RegisterRequest,
    UserPublic,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE_NAME = "paperlens_refresh_token"


def _set_refresh_cookie(response: Response, refresh_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "prod",
        max_age=settings.refresh_token_expire_days * 86400,
        path="/api/auth",
    )


@router.get("/config", response_model=AuthConfigPublic)
def auth_config(settings: Settings = Depends(get_app_settings)) -> AuthConfigPublic:
    return AuthConfigPublic(
        registration_mode=settings.registration_mode,
        sandbox_mode=settings.sandbox_mode,
        sandbox_retention_hours=settings.sandbox_retention_hours,
        sandbox_max_papers_per_user=settings.sandbox_max_papers_per_user,
    )


@router.post("/register", response_model=AuthTokenResponse, status_code=201)
def register(
    req: RegisterRequest,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_app_settings),
) -> AuthTokenResponse:
    token_resp, refresh_token = auth_service.register(req)
    _set_refresh_cookie(response, refresh_token, settings)
    return token_resp


@router.post("/login", response_model=AuthTokenResponse)
def login(
    req: LoginRequest,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_app_settings),
) -> AuthTokenResponse:
    token_resp, refresh_token = auth_service.login(req)
    _set_refresh_cookie(response, refresh_token, settings)
    return token_resp


@router.post("/refresh", response_model=AuthTokenResponse)
def refresh(
    response: Response,
    refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_app_settings),
) -> AuthTokenResponse:
    token_resp, new_refresh = auth_service.refresh(refresh_token)
    _set_refresh_cookie(response, new_refresh, settings)
    return token_resp


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> None:
    auth_service.logout(current_user.id)
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/auth")


@router.get("/me", response_model=UserPublic)
def me(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    return current_user
