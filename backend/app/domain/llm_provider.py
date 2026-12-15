"""Domain schemas for multi-provider LLM configuration."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class LLMProviderPublic(BaseModel):
    id: str
    name: str
    provider_type: str = "openai_compatible"
    base_url: str
    has_api_key: bool = False
    api_key_masked: str = ""
    models: list[str] = Field(default_factory=list)
    default_model: str
    disable_thinking: bool = False
    is_default: bool = False
    is_system_env: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class LLMProviderCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    provider_type: str = Field(default="openai_compatible", max_length=64)
    base_url: str = Field(min_length=1, max_length=512)
    api_key: str = Field(default="", max_length=512)
    models: list[str] = Field(min_length=1)
    default_model: str = Field(default="", max_length=160)
    disable_thinking: bool = False
    is_default: bool = False


class LLMProviderUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    provider_type: str | None = Field(default=None, max_length=64)
    base_url: str | None = Field(default=None, min_length=1, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    models: list[str] | None = Field(default=None, min_length=1)
    default_model: str | None = Field(default=None, max_length=160)
    disable_thinking: bool | None = None
    is_default: bool | None = None


class LLMProviderTestRequest(BaseModel):
    model: str | None = None


class LLMProviderTestResponse(BaseModel):
    ok: bool
    message: str
    latency_ms: int | None = None


class LLMProviderDiscoverModelsRequest(BaseModel):
    provider_type: str = Field(default="openai_compatible", max_length=64)
    base_url: str = Field(min_length=1, max_length=512)
    api_key: str = Field(default="", max_length=512)
    provider_id: str | None = None


class LLMProviderDiscoverModelsResponse(BaseModel):
    ok: bool
    models: list[str] = Field(default_factory=list)
    message: str = ""
