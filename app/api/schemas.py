from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CONVERSATION_ID_PATTERN = r"^[A-Za-z0-9_-]{1,48}$"
ORDER_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


class OrderItemSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_item_id: str
    product_name: str
    quantity: int


class OrderSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: str
    status: str
    ordered_at: datetime
    item_count: int
    total_quantity: int
    items: list[OrderItemSummaryResponse]


class OrderListResponse(BaseModel):
    orders: list[OrderSummaryResponse]


class OrderItemDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_item_id: str
    sku_id: str
    product_name: str
    quantity: int
    unit_price_cents: int
    returned_quantity: int


class OrderDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: str
    status: str
    ordered_at: datetime
    paid_at: datetime | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    items: list[OrderItemDetailResponse]


class LogisticsEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: str
    location: str
    description: str
    occurred_at: datetime


class LogisticsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: str
    current_status: str
    events: list[LogisticsEventResponse]


class ReturnEligibilityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    eligible: bool
    code: str
    reason: str
    max_returnable_quantity: int
    deadline: datetime | None


class ReturnCreateRequest(BaseModel):
    order_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=ORDER_ID_PATTERN,
    )
    order_item_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=ORDER_ID_PATTERN,
    )
    quantity: int = Field(ge=1, le=1000)
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def reason_must_not_be_blank(cls, value: str) -> str:
        reason = value.strip()
        if not reason:
            raise ValueError("reason must not be blank")
        return reason


class ChatRequest(BaseModel):
    """A new customer message in an existing or new conversation."""

    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(
        default=None, pattern=CONVERSATION_ID_PATTERN
    )

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        message = value.strip()
        if not message:
            raise ValueError("message must not be blank")
        return message


class ConfirmationRequest(BaseModel):
    """The customer's answer to a pending confirmation."""

    conversation_id: str = Field(pattern=CONVERSATION_ID_PATTERN)
    answer: Literal["confirm", "cancel"]


class ChatResponse(BaseModel):
    """The result of one completed or paused graph run."""

    conversation_id: str
    status: Literal["completed", "awaiting_confirmation"]
    reply: str = ""
    confirmation: dict[str, Any] | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class ReturnShipmentResponse(BaseModel):
    carrier: str
    tracking_no: str
    status: str
    shipped_at: datetime | None
    received_at: datetime | None


class ReturnRefundResponse(BaseModel):
    amount_cents: int
    currency: str
    status: str
    failure_reason: str | None
    completed_at: datetime | None


class ReturnTimelineResponse(BaseModel):
    status: str
    label: str
    occurred_at: datetime


class ReturnTicketSummaryResponse(BaseModel):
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


class ReturnTicketDetailResponse(ReturnTicketSummaryResponse):
    shipment: ReturnShipmentResponse | None
    refund: ReturnRefundResponse | None
    timeline: list[ReturnTimelineResponse]


class ReturnTicketListResponse(BaseModel):
    tickets: list[ReturnTicketSummaryResponse]
