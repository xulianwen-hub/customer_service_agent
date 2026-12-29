from typing import Annotated

from fastapi import APIRouter, Path, Request

from app.api.dependencies import UserId
from app.api.schemas import (
    ReturnRefundResponse,
    ReturnShipmentResponse,
    ReturnTicketDetailResponse,
    ReturnTicketListResponse,
    ReturnTicketSummaryResponse,
    ReturnTimelineResponse,
)
from app.services.local_commerce import LocalCommerceService

router = APIRouter(prefix="/api/returns", tags=["returns"])

TicketNo = Annotated[
    str,
    Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
]


def get_service(request: Request) -> LocalCommerceService:
    service = getattr(request.app.state, "commerce_service", None)
    if service is None:
        raise RuntimeError("Commerce service is not configured")
    return service


def summary_response(ticket) -> ReturnTicketSummaryResponse:
    return ReturnTicketSummaryResponse(
        ticket_no=ticket.ticket_no,
        order_id=ticket.order_id,
        product_name=ticket.product_name,
        quantity=ticket.quantity,
        status=ticket.status,
        status_label=ticket.status_label,
        next_action=ticket.next_action,
        can_cancel=ticket.can_cancel,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


@router.get("", response_model=ReturnTicketListResponse)
def list_returns(
    request: Request,
    user_id: UserId,
) -> ReturnTicketListResponse:
    """List return applications owned by the current user."""
    tickets = get_service(request).list_return_tickets(user_id=user_id)
    return ReturnTicketListResponse(
        tickets=[summary_response(ticket) for ticket in tickets]
    )


@router.get("/{ticket_no}", response_model=ReturnTicketDetailResponse)
def get_return(
    request: Request,
    user_id: UserId,
    ticket_no: TicketNo,
) -> ReturnTicketDetailResponse:
    """Return current status, next action, shipment and refund progress."""
    detail = get_service(request).get_return_ticket(
        user_id=user_id,
        ticket_no=ticket_no,
    )
    return ReturnTicketDetailResponse(
        **summary_response(detail).model_dump(),
        shipment=(
            ReturnShipmentResponse(
                carrier=detail.shipment.carrier,
                tracking_no=detail.shipment.tracking_no,
                status=detail.shipment.status,
                shipped_at=detail.shipment.shipped_at,
                received_at=detail.shipment.received_at,
            )
            if detail.shipment is not None
            else None
        ),
        refund=(
            ReturnRefundResponse(
                amount_cents=detail.refund.amount_cents,
                currency=detail.refund.currency,
                status=detail.refund.status,
                failure_reason=detail.refund.failure_reason,
                completed_at=detail.refund.completed_at,
            )
            if detail.refund is not None
            else None
        ),
        timeline=[
            ReturnTimelineResponse(
                status=entry.status,
                label=entry.label,
                occurred_at=entry.occurred_at,
            )
            for entry in detail.timeline
        ],
    )
