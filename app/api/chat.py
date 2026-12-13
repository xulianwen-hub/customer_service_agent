from typing import Annotated

from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse

from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    ConfirmationRequest,
)
from app.api.service import AgentChatService, PreparedTurn
from app.api.streaming import encode_events

router = APIRouter(prefix="/api/chat", tags=["chat"])

UserId = Annotated[
    str,
    Header(
        alias="X-User-Id",
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
    ),
]


def get_service(request: Request) -> AgentChatService:
    return request.app.state.chat_service


def sse_response(
    service: AgentChatService, prepared: PreparedTurn
) -> StreamingResponse:
    return StreamingResponse(
        encode_events(service.stream(prepared)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    request: Request,
    user_id: UserId,
) -> ChatResponse:
    """Send a new message and return the completed or paused state."""
    service = get_service(request)
    prepared = await service.prepare_message(
        user_id=user_id,
        message=body.message,
        conversation_id=body.conversation_id,
    )
    outcome = await service.complete(prepared)
    return outcome.response()


@router.post("/stream")
async def chat_stream(
    body: ChatRequest,
    request: Request,
    user_id: UserId,
) -> StreamingResponse:
    """Send a new message and stream its progress as Server-Sent Events."""
    service = get_service(request)
    prepared = await service.prepare_message(
        user_id=user_id,
        message=body.message,
        conversation_id=body.conversation_id,
    )
    return sse_response(service, prepared)


@router.post("/confirm", response_model=ChatResponse)
async def confirm(
    body: ConfirmationRequest,
    request: Request,
    user_id: UserId,
) -> ChatResponse:
    """Confirm or cancel the operation on which a conversation is paused."""
    service = get_service(request)
    prepared = await service.prepare_confirmation(
        user_id=user_id,
        conversation_id=body.conversation_id,
        answer=body.answer,
    )
    outcome = await service.complete(prepared)
    return outcome.response()


@router.post("/confirm/stream")
async def confirm_stream(
    body: ConfirmationRequest,
    request: Request,
    user_id: UserId,
) -> StreamingResponse:
    """Confirm or cancel a pending operation and stream the resumed run."""
    service = get_service(request)
    prepared = await service.prepare_confirmation(
        user_id=user_id,
        conversation_id=body.conversation_id,
        answer=body.answer,
    )
    return sse_response(service, prepared)
