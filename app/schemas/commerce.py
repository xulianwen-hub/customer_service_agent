from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class OrderSummaryItem:
    order_item_id: str
    product_name: str
    quantity: int


@dataclass(frozen=True, slots=True)
class OrderSummary:
    order_id: str
    status: str
    ordered_at: datetime
    item_count: int
    total_quantity: int
    items: tuple[OrderSummaryItem, ...]


@dataclass(frozen=True, slots=True)
class OrderItemDetail:
    order_item_id: str
    sku_id: str
    product_name: str
    quantity: int
    unit_price_cents: int
    returned_quantity: int


@dataclass(frozen=True, slots=True)
class OrderDetail:
    order_id: str
    user_id: str
    status: str
    ordered_at: datetime
    paid_at: datetime | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    items: tuple[OrderItemDetail, ...]


@dataclass(frozen=True, slots=True)
class LogisticsEventDetail:
    status: str
    location: str
    description: str
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class LogisticsDetail:
    order_id: str
    current_status: str
    events: tuple[LogisticsEventDetail, ...]


@dataclass(frozen=True, slots=True)
class ReturnEligibility:
    eligible: bool
    code: str
    reason: str
    max_returnable_quantity: int
    deadline: datetime | None


@dataclass(frozen=True, slots=True)
class AfterSalesTicketResult:
    ticket_id: str
    ticket_no: str
    order_id: str
    order_item_id: str
    quantity: int
    status: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ReturnTicketSummary:
    ticket_no: str
    order_id: str
    product_name: str
    quantity: int
    status: str
    status_label: str
    next_action: str
    can_cancel: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ReturnShipmentDetail:
    carrier: str
    tracking_no: str
    status: str
    shipped_at: datetime | None
    received_at: datetime | None


@dataclass(frozen=True, slots=True)
class ReturnRefundDetail:
    amount_cents: int
    currency: str
    status: str
    failure_reason: str | None
    completed_at: datetime | None


@dataclass(frozen=True, slots=True)
class ReturnTimelineEntry:
    status: str
    label: str
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class ReturnTicketDetail:
    ticket_no: str
    order_id: str
    product_name: str
    quantity: int
    status: str
    status_label: str
    next_action: str
    can_cancel: bool
    created_at: datetime
    updated_at: datetime
    shipment: ReturnShipmentDetail | None
    refund: ReturnRefundDetail | None
    timeline: tuple[ReturnTimelineEntry, ...]


@dataclass(frozen=True, slots=True)
class HandoffRequestResult:
    request_id: str
    request_no: str
    status: str
    created_at: datetime
