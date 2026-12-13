"""Authentication, JWT, Argon2id password hashing, and invite-code management (FR-01)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.base import new_uuid7, utcnow
from app.db.models import InviteCodeORM, UserORM
from app.domain.auth import (
    AuthTokenResponse,
    InviteCodeCreateRequest,
    InviteCodePublic,
    LoginRequest,
    RegisterRequest,
    UserPublic,
)
from app.domain.common import AppError

_ph = PasswordHasher()


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class AuthService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    @staticmethod
    def hash_password(password: str) -> str:
        return _ph.hash(password)

    @staticmethod
    def verify_password(password: str, password_hash: str) -> bool:
        try:
            return _ph.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def create_access_token(self, user: UserORM) -> tuple[str, int]:
        expires_in = self.settings.access_token_expire_minutes * 60
        now = utcnow()
        payload = {
            "sub": user.id,
            "role": user.role,
            "ver": user.token_version,
            "type": "access",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=expires_in)).timestamp()),
        }
        token = jwt.encode(payload, self.settings.secret_key, algorithm="HS256")
        return token, expires_in

    def create_refresh_token(self, user: UserORM) -> str:
        now = utcnow()
        exp = now + timedelta(days=self.settings.refresh_token_expire_days)
        payload = {
            "sub": user.id,
            "ver": user.token_version,
            "type": "refresh",
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
        return jwt.encode(payload, self.settings.secret_key, algorithm="HS256")

    def decode_token(self, token: str, expected_type: str) -> dict[str, object]:
        try:
            payload = jwt.decode(token, self.settings.secret_key, algorithms=["HS256"])
        except jwt.ExpiredSignatureError as exc:
            raise AppError("TOKEN_EXPIRED", "登录状态已过期，请重新登录。", 401) from exc
        except jwt.PyJWTError as exc:
            raise AppError("INVALID_TOKEN", "无效的认证凭证。", 401) from exc

        if payload.get("type") != expected_type:
            raise AppError("INVALID_TOKEN_TYPE", "凭证类型不匹配。", 401)
        return payload

    def get_user_from_access_token(self, token: str) -> UserPublic:
        payload = self.decode_token(token, "access")
        user_id = str(payload.get("sub", ""))
        raw_ver = payload.get("ver")
        token_ver = raw_ver if isinstance(raw_ver, int) else -1
        user = self.db.get(UserORM, user_id)
        if user is None or not user.is_active or user.token_version != token_ver:
            raise AppError("UNAUTHORIZED", "登录状态已失效，请重新登录。", 401)
        return UserPublic.model_validate(user)

    def register(self, req: RegisterRequest) -> tuple[AuthTokenResponse, str]:
        normalized_email = req.email.strip().lower()
        existing = self.db.scalar(select(UserORM).where(UserORM.email == normalized_email))
        if existing is not None:
            raise AppError("EMAIL_ALREADY_REGISTERED", "该邮箱已注册，请直接登录。", 409)

        user_count = self.db.scalar(select(func.count()).select_from(UserORM)) or 0
        is_first_user = user_count == 0

        invite: InviteCodeORM | None = None
        if not is_first_user:
            mode = self.settings.registration_mode
            if mode == "closed":
                raise AppError("REGISTRATION_CLOSED", "当前系统已关闭新用户注册。", 403)
            if mode == "invite":
                if not req.invite_code:
                    raise AppError(
                        "INVITE_CODE_REQUIRED",
                        "当前为邀请码注册模式，请填写邀请码。",
                        400,
                    )
                invite = self.db.get(InviteCodeORM, req.invite_code.strip())
                if invite is None or invite.used_by is not None:
                    raise AppError("INVALID_INVITE_CODE", "邀请码无效或已被使用。", 400)
                expires_at = _as_utc(invite.expires_at)
                if expires_at is not None and expires_at < utcnow():
                    raise AppError("INVITE_CODE_EXPIRED", "邀请码已过期。", 400)

        user = UserORM(
            id=new_uuid7(),
            email=normalized_email,
            password_hash=self.hash_password(req.password),
            display_name=req.display_name.strip(),
            role="admin" if is_first_user else "user",
            is_active=True,
            token_version=0,
        )
        self.db.add(user)
        self.db.flush()

        if invite is not None:
            invite.used_by = user.id

        self.db.commit()
        self.db.refresh(user)

        access_token, expires_in = self.create_access_token(user)
        refresh_token = self.create_refresh_token(user)
        return (
            AuthTokenResponse(
                access_token=access_token,
                expires_in=expires_in,
                user=UserPublic.model_validate(user),
            ),
            refresh_token,
        )

    def login(self, req: LoginRequest) -> tuple[AuthTokenResponse, str]:
        normalized_email = req.email.strip().lower()
        user = self.db.scalar(select(UserORM).where(UserORM.email == normalized_email))
        if user is None:
            raise AppError("INVALID_CREDENTIALS", "邮箱或密码错误。", 401)
        if not user.is_active:
            raise AppError("ACCOUNT_DISABLED", "该账号已被停用，请联系管理员。", 403)

        now = utcnow()
        locked_until = _as_utc(user.locked_until)
        if locked_until is not None and locked_until > now:
            remaining_min = max(1, int((locked_until - now).total_seconds() // 60) + 1)
            raise AppError(
                "ACCOUNT_LOCKED",
                f"连续登录失败次数过多，账号已锁定，请约 {remaining_min} 分钟后重试。",
                429,
                {"locked_until": locked_until.isoformat()},
            )

        if not self.verify_password(req.password, user.password_hash):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= self.settings.login_max_failures:
                user.locked_until = now + timedelta(minutes=self.settings.login_lockout_minutes)
            self.db.commit()
            raise AppError("INVALID_CREDENTIALS", "邮箱或密码错误。", 401)

        user.failed_login_attempts = 0
        user.locked_until = None
        self.db.commit()
        self.db.refresh(user)

        access_token, expires_in = self.create_access_token(user)
        refresh_token = self.create_refresh_token(user)
        return (
            AuthTokenResponse(
                access_token=access_token,
                expires_in=expires_in,
                user=UserPublic.model_validate(user),
            ),
            refresh_token,
        )

    def refresh(self, refresh_token: str | None) -> tuple[AuthTokenResponse, str]:
        if not refresh_token:
            raise AppError("MISSING_REFRESH_TOKEN", "缺少刷新凭证，请重新登录。", 401)
        payload = self.decode_token(refresh_token, "refresh")
        user_id = str(payload.get("sub", ""))
        raw_ver = payload.get("ver")
        token_ver = raw_ver if isinstance(raw_ver, int) else -1
        user = self.db.get(UserORM, user_id)
        if user is None or not user.is_active or user.token_version != token_ver:
            raise AppError("REFRESH_REVOKED", "刷新凭证已失效，请重新登录。", 401)

        access_token, expires_in = self.create_access_token(user)
        new_refresh_token = self.create_refresh_token(user)
        return (
            AuthTokenResponse(
                access_token=access_token,
                expires_in=expires_in,
                user=UserPublic.model_validate(user),
            ),
            new_refresh_token,
        )

    def logout(self, user_id: str) -> None:
        user = self.db.get(UserORM, user_id)
        if user is not None:
            user.token_version += 1
            self.db.commit()

    def create_invite_code(
        self, admin_user: UserPublic, req: InviteCodeCreateRequest
    ) -> InviteCodePublic:
        if admin_user.role != "admin":
            raise AppError("FORBIDDEN", "仅管理员可生成邀请码。", 403)
        code = f"PL-{secrets.token_urlsafe(9)}"
        invite = InviteCodeORM(
            code=code,
            created_by=admin_user.id,
            expires_at=utcnow() + timedelta(days=req.expires_in_days),
        )
        self.db.add(invite)
        self.db.commit()
        self.db.refresh(invite)
        return InviteCodePublic.model_validate(invite)

    def list_invite_codes(self, admin_user: UserPublic) -> list[InviteCodePublic]:
        if admin_user.role != "admin":
            raise AppError("FORBIDDEN", "仅管理员可查看邀请码。", 403)
        rows = self.db.scalars(
            select(InviteCodeORM).order_by(InviteCodeORM.created_at.desc())
        ).all()
        return [InviteCodePublic.model_validate(r) for r in rows]
