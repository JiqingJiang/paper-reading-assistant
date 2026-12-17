"""FastAPI dependency providers (services, current user, admin guard)."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import get_db_session
from app.domain.auth import UserPublic
from app.domain.common import AppError
from app.services.admin_service import AdminEvalService
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from app.services.collection_service import CollectionService
from app.services.methodology_service import MethodologyService
from app.services.paper_service import PaperService
from app.services.telemetry_service import TelemetryService
from app.services.workflow_service import WorkflowService

_bearer = HTTPBearer(auto_error=False)


def get_app_settings() -> Settings:
    return get_settings()


def get_db() -> Generator[Session, None, None]:
    yield from get_db_session()


def get_auth_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> AuthService:
    return AuthService(db=db, settings=settings)


def get_paper_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PaperService:
    return PaperService(db=db, settings=settings)


def get_collection_service(db: Session = Depends(get_db)) -> CollectionService:
    return CollectionService(db=db)


def get_methodology_service(db: Session = Depends(get_db)) -> MethodologyService:
    return MethodologyService(db=db)


def get_chat_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ChatService:
    return ChatService(db=db, settings=settings)


def get_workflow_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> WorkflowService:
    return WorkflowService(db=db, settings=settings)


def get_admin_eval_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> AdminEvalService:
    return AdminEvalService(db=db, settings=settings)


def get_telemetry_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> TelemetryService:
    return TelemetryService(db=db, settings=settings)


def check_db_health(db: Session = Depends(get_db)) -> bool:
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    x_paperlens_token: str | None = Header(default=None, alias="X-PaperLens-Token"),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserPublic:
    token = (x_paperlens_token or "").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token and credentials is not None:
        token = credentials.credentials
    if not token:
        raise AppError("UNAUTHORIZED", "请先登录。", 401)
    return auth_service.get_user_from_access_token(token)


def get_admin_user(user: UserPublic = Depends(get_current_user)) -> UserPublic:
    if user.role != "admin":
        raise AppError("FORBIDDEN", "需要管理员权限。", 403)
    return user
