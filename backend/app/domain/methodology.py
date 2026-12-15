"""Research methodology playbook domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MethodologyScope = Literal["paper", "multi", "both"]


class MethodologyStep(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=1, max_length=500)


class MethodologyPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    scope: MethodologyScope
    description: str
    default_prompt: str
    recommended_mode: Literal["auto", "fast", "agentic"] = "auto"
    steps: list[MethodologyStep] = Field(default_factory=list)
    system_hint: str = ""
    is_builtin: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MethodologyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scope: MethodologyScope = "both"
    description: str = Field(default="", max_length=300)
    default_prompt: str = Field(default="", max_length=500)
    recommended_mode: Literal["auto", "fast", "agentic"] = "auto"
    steps: list[MethodologyStep] = Field(min_length=1, max_length=15)
    system_hint: str = Field(default="", max_length=1500)


class MethodologyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    scope: MethodologyScope | None = None
    description: str | None = Field(default=None, max_length=300)
    default_prompt: str | None = Field(default=None, max_length=500)
    recommended_mode: Literal["auto", "fast", "agentic"] | None = None
    steps: list[MethodologyStep] | None = Field(default=None, min_length=1, max_length=15)
    system_hint: str | None = Field(default=None, max_length=1500)
