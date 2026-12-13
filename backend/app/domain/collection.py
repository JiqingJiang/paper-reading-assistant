"""Collection (课题) domain models."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CollectionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    name: str
    description: str = ""
    paper_count: int = 0
    created_at: datetime
    updated_at: datetime


class CollectionCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)


class CollectionUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)


class CollectionAddPapersRequest(BaseModel):
    paper_ids: list[str] = Field(min_length=1, max_length=100)


class CollectionAddPapersResponse(BaseModel):
    collection_id: str
    added_count: int
    skipped_count: int
