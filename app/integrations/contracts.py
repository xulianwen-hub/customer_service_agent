from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol


def _require_text(value: str, field: str) -> None:
    if not value.strip():
        raise ValueError(f"{field} must not be blank")


class IntegrationRecordNotFoundError(LookupError):
    """The external system has no record for the requested identifier."""


class IntegrationIdempotencyConflictError(RuntimeError):
    """An idempotency key was reused with a different command."""


@dataclass(frozen=True, slots=True)
class ExternalOrderItem:
    order_item_id: str
    sku_id: str
    product_name: str
    quantity: int
    unit_price_cents: int
    returned_quantity: int


@dataclass(frozen=True, slots=True)
class ExternalOrder:
    order_id: str
    user_id: str
    status: str
    ordered_at: datetime
    paid_at: datetime | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    items: tuple[ExternalOrderItem, ...]


class OrderPort(Protocol):
    """Read access to the authoritative commerce/order system."""

    def list_orders(self, *, user_id: str) -> list[ExternalOrder]: ...

    def get_order(self, *, user_id: str, order_id: str) -> ExternalOrder: ...


@dataclass(frozen=True, slots=True)
class ReturnShipmentRegistration:
    ticket_id: str
    order_id: str
    user_id: str
    idempotency_key: str

    def __post_init__(self) -> None:
        for field in ("ticket_id", "order_id", "user_id", "idempotency_key"):
            _require_text(getattr(self, field), field)


class ExternalShipmentStatus(StrEnum):
    CREATED = "CREATED"
    IN_TRANSIT = "IN_TRANSIT"
    RECEIVED = "RECEIVED"
    EXCEPTION = "EXCEPTION"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True, slots=True)
class ReturnShipmentReceipt:
    provider_shipment_id: str
    carrier: str
    tracking_no: str
    status: ExternalShipmentStatus
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TrackingEvent:
    status: ExternalShipmentStatus
    location: str
    description: str
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class ReturnShipmentTracking:
    provider_shipment_id: str
    carrier: str
    tracking_no: str
    status: ExternalShipmentStatus
    events: tuple[TrackingEvent, ...]


class ReturnLogisticsPort(Protocol):
    """Operations needed from a reverse-logistics provider."""

    def register_return_shipment(
        self, command: ReturnShipmentRegistration
    ) -> ReturnShipmentReceipt: ...

    def get_return_tracking(
        self, *, carrier: str, tracking_no: str
    ) -> ReturnShipmentTracking: ...


class ExternalRefundStatus(StrEnum):
    PROCESSING = "PROCESSING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class RefundCommand:
    ticket_id: str
    order_id: str
    refund_id: str
    amount_cents: int
    currency: str
    idempotency_key: str

    def __post_init__(self) -> None:
        for field in (
            "ticket_id",
            "order_id",
            "refund_id",
            "currency",
            "idempotency_key",
        ):
            _require_text(getattr(self, field), field)
        if self.amount_cents <= 0:
            raise ValueError("amount_cents must be positive")
        if len(self.currency) != 3:
            raise ValueError("currency must be a three-letter ISO code")


@dataclass(frozen=True, slots=True)
class RefundReceipt:
    provider_refund_id: str | None
    status: ExternalRefundStatus
    failure_code: str | None = None
    failure_message: str | None = None


class PaymentPort(Protocol):
    """Idempotent refund operations exposed by the payment provider."""

    def create_refund(self, command: RefundCommand) -> RefundReceipt: ...

    def get_refund(self, *, provider_refund_id: str) -> RefundReceipt: ...

    def get_refund_by_idempotency_key(
        self, *, idempotency_key: str
    ) -> RefundReceipt: ...
