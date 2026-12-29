from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel, ConfigDict

from app.api.ops import OperatorId
from app.domain.reliability import OutboxStatus
from app.services.reliability import OutboxRecoveryService

router = APIRouter(prefix="/api/ops/reliability", tags=["operations-reliability"])

EventId = Annotated[
    str,
    Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
]


class OutboxEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    aggregate_type: str
    aggregate_id: str
    event_type: str
    payload: dict
    status: str
    attempt_count: int
    max_attempts: int
    available_at: datetime
    lease_owner: str | None
    lease_expires_at: datetime | None
    last_error: str | None
    requeue_count: int
    last_requeued_by: str | None
    created_at: datetime
    updated_at: datetime
    processed_at: datetime | None


class OutboxListResponse(BaseModel):
    events: list[OutboxEventResponse]


def get_service(request: Request) -> OutboxRecoveryService:
    service = getattr(request.app.state, "outbox_recovery_service", None)
    if service is None:
        raise RuntimeError("Outbox recovery service is not configured")
    return service


@router.get("/outbox", response_model=OutboxListResponse)
def list_outbox_events(
    request: Request,
    operator_id: OperatorId,
    status: OutboxStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> OutboxListResponse:
    events = get_service(request).list_events(
        operator_id=operator_id,
        status=status,
        limit=limit,
    )
    return OutboxListResponse(
        events=[
            OutboxEventResponse.model_validate(event)
            for event in events
        ]
    )


@router.post(
    "/outbox/{event_id}/requeue",
    response_model=OutboxEventResponse,
)
def requeue_outbox_event(
    request: Request,
    event_id: EventId,
    operator_id: OperatorId,
) -> OutboxEventResponse:
    event = get_service(request).requeue_dead_letter(
        operator_id=operator_id,
        event_id=event_id,
    )
    return OutboxEventResponse.model_validate(event)
