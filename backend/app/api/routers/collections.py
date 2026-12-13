"""Collection (课题) endpoints (FR-02)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_collection_service, get_current_user
from app.domain.auth import UserPublic
from app.domain.collection import (
    CollectionAddPapersRequest,
    CollectionAddPapersResponse,
    CollectionCreateRequest,
    CollectionPublic,
    CollectionUpdateRequest,
)
from app.services.collection_service import CollectionService

router = APIRouter(prefix="/collections", tags=["collections"])


@router.get("", response_model=list[CollectionPublic])
def list_collections(
    current_user: UserPublic = Depends(get_current_user),
    service: CollectionService = Depends(get_collection_service),
) -> list[CollectionPublic]:
    return service.list_collections(current_user.id)


@router.post("", response_model=CollectionPublic, status_code=201)
def create_collection(
    req: CollectionCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
    service: CollectionService = Depends(get_collection_service),
) -> CollectionPublic:
    return service.create_collection(current_user.id, req)


@router.get("/{collection_id}", response_model=CollectionPublic)
def get_collection(
    collection_id: str,
    current_user: UserPublic = Depends(get_current_user),
    service: CollectionService = Depends(get_collection_service),
) -> CollectionPublic:
    return service.get_collection(current_user.id, collection_id)


@router.patch("/{collection_id}", response_model=CollectionPublic)
def update_collection(
    collection_id: str,
    req: CollectionUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    service: CollectionService = Depends(get_collection_service),
) -> CollectionPublic:
    return service.update_collection(current_user.id, collection_id, req)


@router.delete("/{collection_id}", status_code=204)
def delete_collection(
    collection_id: str,
    current_user: UserPublic = Depends(get_current_user),
    service: CollectionService = Depends(get_collection_service),
) -> None:
    service.delete_collection(current_user.id, collection_id)


@router.post("/{collection_id}/papers", response_model=CollectionAddPapersResponse)
def add_papers_to_collection(
    collection_id: str,
    req: CollectionAddPapersRequest,
    current_user: UserPublic = Depends(get_current_user),
    service: CollectionService = Depends(get_collection_service),
) -> CollectionAddPapersResponse:
    return service.add_papers(current_user.id, collection_id, req)


@router.delete("/{collection_id}/papers/{paper_id}", status_code=204)
def remove_paper_from_collection(
    collection_id: str,
    paper_id: str,
    current_user: UserPublic = Depends(get_current_user),
    service: CollectionService = Depends(get_collection_service),
) -> None:
    service.remove_paper(current_user.id, collection_id, paper_id)
