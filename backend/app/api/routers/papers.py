"""Paper upload, listing, metadata, status, and file streaming endpoints (FR-02, 03, 04)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse

from app.api.deps import get_current_user, get_paper_service
from app.domain.auth import UserPublic
from app.domain.common import PaginatedResponse
from app.domain.paper import (
    PaperStatusResponse,
    PaperSummary,
    PaperUpdateRequest,
    PaperUploadBatchResponse,
    ReparseRequest,
)
from app.services.paper_service import PaperService

router = APIRouter(prefix="/papers", tags=["papers"])


@router.post("", response_model=PaperUploadBatchResponse, status_code=201)
async def upload_papers(
    files: list[UploadFile] = File(...),
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> PaperUploadBatchResponse:
    payload: list[tuple[str, bytes]] = []
    for f in files:
        content = await f.read()
        payload.append((f.filename or "untitled.pdf", content))
    results = paper_service.upload_batch(current_user.id, payload)
    return PaperUploadBatchResponse(results=results)


@router.get("", response_model=PaginatedResponse[PaperSummary])
def list_papers(
    collection_id: str | None = None,
    tag: str | None = None,
    status: str | None = None,
    q: str | None = None,
    year: int | None = None,
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> PaginatedResponse[PaperSummary]:
    return paper_service.list_papers(
        current_user.id,
        collection_id=collection_id,
        tag=tag,
        status=status,
        q=q,
        year=year,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get("/{paper_id}", response_model=PaperSummary)
def get_paper(
    paper_id: str,
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> PaperSummary:
    return paper_service.get_paper(current_user.id, paper_id)


@router.patch("/{paper_id}", response_model=PaperSummary)
def update_paper(
    paper_id: str,
    req: PaperUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> PaperSummary:
    return paper_service.update_paper(current_user.id, paper_id, req)


@router.delete("/{paper_id}", status_code=204)
def delete_paper(
    paper_id: str,
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> None:
    paper_service.delete_paper(current_user.id, paper_id)


@router.get("/{paper_id}/status", response_model=PaperStatusResponse)
def get_paper_status(
    paper_id: str,
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> PaperStatusResponse:
    return paper_service.get_status(current_user.id, paper_id)


@router.post("/{paper_id}/reparse", response_model=PaperStatusResponse)
def reparse_paper(
    paper_id: str,
    req: ReparseRequest,
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> PaperStatusResponse:
    return paper_service.request_reparse(current_user.id, paper_id, req)


@router.get("/{paper_id}/file")
def get_paper_file(
    paper_id: str,
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> FileResponse:
    path, filename = paper_service.get_pdf_file(current_user.id, paper_id)
    return FileResponse(path=path, media_type="application/pdf", filename=filename)
