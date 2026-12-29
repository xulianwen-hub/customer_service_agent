from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.domain.after_sales import (
    AfterSalesAction,
    AfterSalesActorType,
    AfterSalesStatus,
    TransitionAudit,
    transition_status,
)
from app.domain.after_sales import (
    InvalidAfterSalesTransitionError as DomainTransitionError,
)
from app.models import AfterSalesEvent, AfterSalesTicket
from app.services.exceptions import InvalidAfterSalesTransitionError


def _parse_status(value: str) -> AfterSalesStatus:
    try:
        return AfterSalesStatus(value)
    except ValueError as error:
        raise ValueError(f"Unknown after-sales status stored in database: {value}") from error


def record_return_submission(
    session: Session,
    ticket: AfterSalesTicket,
    *,
    occurred_at: datetime,
    actor_type: AfterSalesActorType,
    actor_id: str,
    details: Mapping[str, Any] | None = None,
) -> None:
    """Write the initial audit event in the ticket creation transaction."""
    if ticket.status != AfterSalesStatus.PENDING_REVIEW.value:
        raise ValueError("A new return ticket must begin in PENDING_REVIEW")

    session.add(
        AfterSalesEvent(
            event_id=str(uuid4()),
            ticket_id=ticket.ticket_id,
            event_type=AfterSalesAction.SUBMIT_RETURN.value,
            from_status=None,
            to_status=AfterSalesStatus.PENDING_REVIEW.value,
            actor_type=actor_type.value,
            actor_id=actor_id,
            details=dict(details or {}),
            occurred_at=occurred_at,
        )
    )


def apply_after_sales_transition(
    session: Session,
    ticket: AfterSalesTicket,
    action: AfterSalesAction,
    *,
    occurred_at: datetime,
    audit: TransitionAudit,
) -> AfterSalesStatus:
    """Apply and audit one legal transition inside the caller's transaction."""
    current = _parse_status(ticket.status)
    try:
        target = transition_status(current, action)
    except DomainTransitionError as error:
        raise InvalidAfterSalesTransitionError(
            error.current, error.action, error.allowed_actions
        ) from error

    ticket.status = target.value
    ticket.updated_at = occurred_at
    if target is AfterSalesStatus.APPROVED_AWAITING_SHIPMENT:
        ticket.approved_at = occurred_at
    elif target is AfterSalesStatus.CANCELLED:
        ticket.cancelled_at = occurred_at
    elif target is AfterSalesStatus.COMPLETED:
        ticket.completed_at = occurred_at

    session.add(
        AfterSalesEvent(
            event_id=str(uuid4()),
            ticket_id=ticket.ticket_id,
            event_type=action.value,
            from_status=current.value,
            to_status=target.value,
            actor_type=audit.actor_type.value,
            actor_id=audit.actor_id,
            details=dict(audit.details),
            occurred_at=occurred_at,
        )
    )
    return target
