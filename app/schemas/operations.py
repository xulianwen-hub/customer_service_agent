from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class OperatorTicketSummary:
    ticket_no: str
    order_id: str
    customer_id: str
    product_name: str
    quantity: int
    status: str
    status_label: str
    assigned_operator_id: str | None
    assigned_operator_name: str | None
    version_id: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class OperatorEventDetail:
    event_type: str
    from_status: str | None
    to_status: str
    actor_type: str
    actor_id: str
    details: dict[str, Any]
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class OperatorReviewDetail:
    decision: str
    notes: str
    reviewer_id: str
    reviewed_at: datetime


@dataclass(frozen=True, slots=True)
class OperatorShipmentDetail:
    shipment_id: str
    carrier: str
    tracking_no: str
    status: str
    shipped_at: datetime | None
    received_at: datetime | None


@dataclass(frozen=True, slots=True)
class OperatorInspectionDetail:
    inspection_id: str
    result: str
    notes: str
    inspector_id: str
    inspected_at: datetime


@dataclass(frozen=True, slots=True)
class OperatorRefundAttemptDetail:
    attempt_id: str
    attempt_number: int
    status: str
    provider_refund_id: str | None
    failure_code: str | None
    failure_message: str | None
    idempotency_key: str
    created_at: datetime
    completed_at: datetime | None


@dataclass(frozen=True, slots=True)
class OperatorRefundDetail:
    refund_id: str
    amount_cents: int
    currency: str
    status: str
    failure_code: str | None
    failure_message: str | None
    attempts: tuple[OperatorRefundAttemptDetail, ...]
    completed_at: datetime | None


@dataclass(frozen=True, slots=True)
class OperatorNoteDetail:
    note_id: str
    author_id: str
    content: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class OperatorTicketDetail(OperatorTicketSummary):
    reason: str
    order_item_id: str
    unit_price_cents: int
    review: OperatorReviewDetail | None
    shipment: OperatorShipmentDetail | None
    inspection: OperatorInspectionDetail | None
    refund: OperatorRefundDetail | None
    events: tuple[OperatorEventDetail, ...]
    notes: tuple[OperatorNoteDetail, ...]


@dataclass(frozen=True, slots=True)
class OperatorCommandResult:
    operation: str
    ticket_no: str
    status: str
    assigned_operator_id: str | None
    ticket_version: int
    entity_id: str | None
    message: str
