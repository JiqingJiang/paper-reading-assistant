"""Paper upload, listing, metadata, status, and file streaming endpoints (FR-02, 03, 04)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse

from app.api.deps import get_current_user, get_paper_service
from app.domain.auth import UserPublic
from app.domain.common import PaginatedResponse
from app.domain.document import ParsedDocument, ParseQuality
from app.domain.paper import (
    DemoSampleResponse,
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


@router.post("/demo-sample", response_model=DemoSampleResponse, status_code=201)
def load_demo_sample(
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> DemoSampleResponse:
    return paper_service.load_demo_sample(current_user.id)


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


@router.get("/{paper_id}/parsed", response_model=ParsedDocument)
def get_paper_parsed(
    paper_id: str,
    pages: str | None = Query(default=None, description="Comma-separated 0-based page indices"),
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> ParsedDocument:
    pages_filter: set[int] | None = None
    if pages:
        pages_filter = {int(p.strip()) for p in pages.split(",") if p.strip().isdigit()}
    return paper_service.get_parsed_document(current_user.id, paper_id, pages_filter=pages_filter)


@router.get("/{paper_id}/quality", response_model=ParseQuality)
def get_paper_quality(
    paper_id: str,
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> ParseQuality:
    return paper_service.get_quality(current_user.id, paper_id)


@router.get("/{paper_id}/pages/{page_index}/image")
def get_paper_page_image(
    paper_id: str,
    page_index: int,
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> FileResponse:
    path = paper_service.get_page_image(current_user.id, paper_id, page_index)
    return FileResponse(path=path, media_type="image/png")


@router.get("/{paper_id}/blocks/{block_id}/image")
def get_paper_block_image(
    paper_id: str,
    block_id: str,
    current_user: UserPublic = Depends(get_current_user),
    paper_service: PaperService = Depends(get_paper_service),
) -> FileResponse:
    path = paper_service.get_block_image(current_user.id, paper_id, block_id)
    return FileResponse(path=path, media_type="image/png")
