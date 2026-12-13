"""Research workflow routers: PaperCard, CompareTable, ReviewDraft, Notes, QuickAsk & Import."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.api.deps import get_current_user, get_workflow_service
from app.domain.auth import UserPublic
from app.domain.paper import PaperSummary
from app.domain.workflows import (
    CompareCellRegenerateRequest,
    CompareCellUpdateRequest,
    CompareCreateRequest,
    CompareTablePublic,
    NoteCreateRequest,
    NotePublic,
    NoteUpdateRequest,
    PaperCardPublic,
    PaperImportRequest,
    QuickAskRequest,
    QuickAskResponse,
    ReviewCreateRequest,
    ReviewDraftPublic,
    ReviewOutlineUpdateRequest,
)
from app.services.workflow_service import WorkflowService

router = APIRouter(tags=["workflows"])


# === Paper Card & arXiv/DOI Import ===
@router.get("/papers/{paper_id}/card", response_model=PaperCardPublic)
def get_paper_card(
    paper_id: str,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> PaperCardPublic:
    return svc.get_or_generate_card(current_user.id, paper_id, force_regenerate=False)


@router.post("/papers/{paper_id}/card/regenerate", response_model=PaperCardPublic)
def regenerate_paper_card(
    paper_id: str,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> PaperCardPublic:
    return svc.get_or_generate_card(current_user.id, paper_id, force_regenerate=True)


@router.post("/papers/import", response_model=PaperSummary, status_code=201)
def import_paper(
    req: PaperImportRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> PaperSummary:
    return svc.import_paper(current_user.id, req)


# === Selection Quick Ask ===
@router.post("/chat/quick", response_model=QuickAskResponse)
def quick_ask(
    req: QuickAskRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> QuickAskResponse:
    return svc.quick_ask(current_user.id, req)


# === Comparison Tables ===
@router.get("/compare", response_model=list[CompareTablePublic])
def list_compares(
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> list[CompareTablePublic]:
    return svc.list_compares(current_user.id)


@router.post("/compare", response_model=CompareTablePublic, status_code=201)
def create_compare(
    req: CompareCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> CompareTablePublic:
    return svc.create_compare(current_user.id, req)


@router.get("/compare/{compare_id}", response_model=CompareTablePublic)
def get_compare(
    compare_id: str,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> CompareTablePublic:
    return svc.get_compare(current_user.id, compare_id)


@router.patch("/compare/{compare_id}/cells", response_model=CompareTablePublic)
def update_compare_cell(
    compare_id: str,
    req: CompareCellUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> CompareTablePublic:
    return svc.update_compare_cell(current_user.id, compare_id, req)


@router.post("/compare/{compare_id}/cells/regenerate", response_model=CompareTablePublic)
def regenerate_compare_cell(
    compare_id: str,
    req: CompareCellRegenerateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> CompareTablePublic:
    return svc.regenerate_compare_cell(current_user.id, compare_id, req)


@router.get("/compare/{compare_id}/export")
def export_compare(
    compare_id: str,
    format: str = Query(default="md", pattern="^(md|csv|xlsx)$"),
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> Response:
    data, media_type, filename = svc.export_compare(current_user.id, compare_id, format)
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# === Review Drafts ===
@router.get("/reviews", response_model=list[ReviewDraftPublic])
def list_reviews(
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> list[ReviewDraftPublic]:
    return svc.list_reviews(current_user.id)


@router.post("/reviews", response_model=ReviewDraftPublic, status_code=201)
def create_review(
    req: ReviewCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> ReviewDraftPublic:
    return svc.create_review(current_user.id, req)


@router.get("/reviews/{review_id}", response_model=ReviewDraftPublic)
def get_review(
    review_id: str,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> ReviewDraftPublic:
    return svc.get_review(current_user.id, review_id)


@router.put("/reviews/{review_id}/outline", response_model=ReviewDraftPublic)
def update_review_outline(
    review_id: str,
    req: ReviewOutlineUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> ReviewDraftPublic:
    return svc.update_review_outline(current_user.id, review_id, req)


@router.post("/reviews/{review_id}/draft", response_model=ReviewDraftPublic)
def generate_review_draft(
    review_id: str,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> ReviewDraftPublic:
    return svc.generate_review_draft(current_user.id, review_id)


@router.get("/reviews/{review_id}/export")
def export_review(
    review_id: str,
    format: str = Query(default="md", pattern="^(md|docx)$"),
    style: str | None = Query(default=None, pattern="^(gbt7714|apa)$"),
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> Response:
    data, media_type, filename = svc.export_review(current_user.id, review_id, format, style)
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# === Notes ===
@router.get("/notes", response_model=list[NotePublic])
def list_notes(
    paper_id: str | None = None,
    collection_id: str | None = None,
    q: str | None = None,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> list[NotePublic]:
    return svc.list_notes(current_user.id, paper_id=paper_id, collection_id=collection_id, q=q)


@router.post("/notes", response_model=NotePublic, status_code=201)
def create_note(
    req: NoteCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> NotePublic:
    return svc.create_note(current_user.id, req)


@router.patch("/notes/{note_id}", response_model=NotePublic)
def update_note(
    note_id: str,
    req: NoteUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> NotePublic:
    return svc.update_note(current_user.id, note_id, req)


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(
    note_id: str,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> None:
    svc.delete_note(current_user.id, note_id)


@router.get("/notes/export")
def export_notes(
    paper_id: str | None = None,
    current_user: UserPublic = Depends(get_current_user),
    svc: WorkflowService = Depends(get_workflow_service),
) -> Response:
    data = svc.export_notes_markdown(current_user.id, paper_id=paper_id)
    return Response(
        content=data,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="paperlens-notes.md"'},
    )
