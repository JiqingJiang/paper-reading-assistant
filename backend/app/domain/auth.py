"""Authentication and user domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

UserRole = Literal["user", "admin"]


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    display_name: str
    role: UserRole
    is_active: bool
    daily_quota_override: int | None = None
    created_at: datetime


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)
    invite_code: str | None = Field(default=None, max_length=64)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserPublic


class InviteCodeCreateRequest(BaseModel):
    expires_in_days: int = Field(default=7, ge=1, le=365)


class InviteCodePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    created_by: str
    used_by: str | None = None
    expires_at: datetime | None = None
    created_at: datetime


class AuthConfigPublic(BaseModel):
    registration_mode: Literal["open", "invite", "closed"]
    sandbox_mode: bool = False
    sandbox_retention_hours: int = 24
    sandbox_max_papers_per_user: int = 5
