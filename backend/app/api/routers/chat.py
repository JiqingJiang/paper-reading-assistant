"""Chat session, SSE grounded QA, and feedback endpoints (FR-10..16, FR-33)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.api.deps import get_chat_service, get_current_user
from app.domain.auth import UserPublic
from app.domain.citation import (
    ChatMessageCreateRequest,
    ChatMessagePublic,
    ChatSessionCreateRequest,
    ChatSessionPublic,
    ChatSessionUpdateRequest,
    FeedbackCreateRequest,
    FeedbackPublic,
)
from app.services.chat_service import ChatService

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get("/sessions", response_model=list[ChatSessionPublic])
def list_sessions(
    current_user: UserPublic = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> list[ChatSessionPublic]:
    return chat_service.list_sessions(current_user.id)


@router.post("/sessions", response_model=ChatSessionPublic, status_code=201)
def create_session(
    req: ChatSessionCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatSessionPublic:
    return chat_service.create_session(current_user.id, req)


@router.patch("/sessions/{session_id}", response_model=ChatSessionPublic)
def update_session(
    session_id: str,
    req: ChatSessionUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatSessionPublic:
    return chat_service.update_session(current_user.id, session_id, req)


@router.post("/sessions/{session_id}/memory/refresh", response_model=ChatSessionPublic)
def refresh_session_memory(
    session_id: str,
    current_user: UserPublic = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatSessionPublic:
    return chat_service.refresh_session_memory(current_user.id, session_id)


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(
    session_id: str,
    current_user: UserPublic = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> None:
    chat_service.delete_session(current_user.id, session_id)


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessagePublic])
def list_messages(
    session_id: str,
    current_user: UserPublic = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> list[ChatMessagePublic]:
    return chat_service.list_messages(current_user.id, session_id)


@router.post("/sessions/{session_id}/messages")
def send_message_sse(
    session_id: str,
    req: ChatMessageCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> StreamingResponse:
    return StreamingResponse(
        chat_service.stream_answer(current_user.id, session_id, req),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/messages/{message_id}/feedback", response_model=FeedbackPublic, status_code=201)
def submit_feedback(
    message_id: str,
    req: FeedbackCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> FeedbackPublic:
    return chat_service.submit_feedback(current_user.id, message_id, req)
