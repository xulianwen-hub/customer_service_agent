from typing import Annotated

from fastapi import APIRouter, Header, Path, Query, Request

from app.api.dependencies import OperatorId
from app.api.ops_schemas import (
    InspectionCompletionRequest,
    InternalNoteRequest,
    OperatorCommandResponse,
    OperatorTicketDetailResponse,
    OperatorTicketListResponse,
    OperatorTicketSummaryResponse,
    RejectionRequest,
    ReviewRequest,
    ShipmentRequest,
)
from app.domain.after_sales import AfterSalesStatus
from app.services.operations import AfterSalesOperationsService

router = APIRouter(prefix="/api/ops", tags=["operations"])

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_.:-]+$",
    ),
]

TicketNo = Annotated[
    str,
    Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
]


class OperationsAPIError(Exception):
    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def get_service(request: Request) -> AfterSalesOperationsService:
    service = getattr(request.app.state, "operations_service", None)
    if service is None:
        raise RuntimeError("Operations service is not configured")
    return service


@router.get("/returns", response_model=OperatorTicketListResponse)
def list_returns(
    request: Request,
    operator_id: OperatorId,
    status: AfterSalesStatus | None = None,
    assigned_to_me: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OperatorTicketListResponse:
    tickets = get_service(request).list_tickets(
        operator_id=operator_id,
        status=status,
        assigned_to_me=assigned_to_me,
        limit=limit,
        offset=offset,
    )
    return OperatorTicketListResponse(
        tickets=[
            OperatorTicketSummaryResponse.model_validate(ticket)
            for ticket in tickets
        ]
    )


@router.get("/returns/{ticket_no}", response_model=OperatorTicketDetailResponse)
def get_return(
    request: Request,
    ticket_no: TicketNo,
    operator_id: OperatorId,
) -> OperatorTicketDetailResponse:
    detail = get_service(request).get_ticket(
        operator_id=operator_id,
        ticket_no=ticket_no,
    )
    return OperatorTicketDetailResponse.model_validate(detail)


def command_response(result) -> OperatorCommandResponse:
    return OperatorCommandResponse.model_validate(result)


@router.post(
    "/returns/{ticket_no}/claim",
    response_model=OperatorCommandResponse,
)
def claim_return(
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).claim_ticket(
            operator_id=operator_id,
            ticket_no=ticket_no,
            idempotency_key=idempotency_key,
        )
    )


@router.post(
    "/returns/{ticket_no}/release",
    response_model=OperatorCommandResponse,
)
def release_return(
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).release_ticket(
            operator_id=operator_id,
            ticket_no=ticket_no,
            idempotency_key=idempotency_key,
        )
    )


@router.post(
    "/returns/{ticket_no}/approve",
    response_model=OperatorCommandResponse,
)
def approve_return(
    body: ReviewRequest,
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).approve_ticket(
            operator_id=operator_id,
            ticket_no=ticket_no,
            notes=body.notes,
            idempotency_key=idempotency_key,
        )
    )


@router.post(
    "/returns/{ticket_no}/reject",
    response_model=OperatorCommandResponse,
)
def reject_return(
    body: RejectionRequest,
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).reject_ticket(
            operator_id=operator_id,
            ticket_no=ticket_no,
            notes=body.notes,
            idempotency_key=idempotency_key,
        )
    )


@router.post(
    "/returns/{ticket_no}/shipment",
    response_model=OperatorCommandResponse,
)
def register_shipment(
    body: ShipmentRequest,
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).register_return_shipment(
            operator_id=operator_id,
            ticket_no=ticket_no,
            carrier=body.carrier,
            tracking_no=body.tracking_no,
            idempotency_key=idempotency_key,
        )
    )


@router.post(
    "/returns/{ticket_no}/shipment/received",
    response_model=OperatorCommandResponse,
)
def mark_shipment_received(
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).mark_shipment_received(
            operator_id=operator_id,
            ticket_no=ticket_no,
            idempotency_key=idempotency_key,
        )
    )


@router.post(
    "/returns/{ticket_no}/inspection/start",
    response_model=OperatorCommandResponse,
)
def start_inspection(
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).begin_inspection(
            operator_id=operator_id,
            ticket_no=ticket_no,
            idempotency_key=idempotency_key,
        )
    )


@router.post(
    "/returns/{ticket_no}/inspection/complete",
    response_model=OperatorCommandResponse,
)
def complete_inspection(
    body: InspectionCompletionRequest,
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).complete_inspection(
            operator_id=operator_id,
            ticket_no=ticket_no,
            result=body.result,
            notes=body.notes,
            idempotency_key=idempotency_key,
        )
    )


@router.post(
    "/returns/{ticket_no}/refund",
    response_model=OperatorCommandResponse,
)
def create_refund(
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).create_refund(
            operator_id=operator_id,
            ticket_no=ticket_no,
            idempotency_key=idempotency_key,
        )
    )


@router.post(
    "/returns/{ticket_no}/refund/retry",
    response_model=OperatorCommandResponse,
)
def retry_refund(
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).retry_refund(
            operator_id=operator_id,
            ticket_no=ticket_no,
            idempotency_key=idempotency_key,
        )
    )


@router.post(
    "/returns/{ticket_no}/notes",
    response_model=OperatorCommandResponse,
)
def add_note(
    body: InternalNoteRequest,
    request: Request,
    ticket_no: TicketNo,
    idempotency_key: IdempotencyKey,
    operator_id: OperatorId,
) -> OperatorCommandResponse:
    return command_response(
        get_service(request).add_internal_note(
            operator_id=operator_id,
            ticket_no=ticket_no,
            content=body.content,
            idempotency_key=idempotency_key,
        )
    )
