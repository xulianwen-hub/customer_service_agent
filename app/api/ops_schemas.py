from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class OpsModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OperatorTicketSummaryResponse(OpsModel):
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


class OperatorTicketListResponse(OpsModel):
    tickets: list[OperatorTicketSummaryResponse]


class OperatorEventResponse(OpsModel):
    event_type: str
    from_status: str | None
    to_status: str
    actor_type: str
    actor_id: str
    details: dict[str, Any]
    occurred_at: datetime


class OperatorReviewResponse(OpsModel):
    decision: str
    notes: str
    reviewer_id: str
    reviewed_at: datetime


class OperatorShipmentResponse(OpsModel):
    shipment_id: str
    carrier: str
    tracking_no: str
    status: str
    shipped_at: datetime | None
    received_at: datetime | None


class OperatorInspectionResponse(OpsModel):
    inspection_id: str
    result: str
    notes: str
    inspector_id: str
    inspected_at: datetime


class OperatorRefundAttemptResponse(OpsModel):
    attempt_id: str
    attempt_number: int
    status: str
    provider_refund_id: str | None
    failure_code: str | None
    failure_message: str | None
    idempotency_key: str
    created_at: datetime
    completed_at: datetime | None


class OperatorRefundResponse(OpsModel):
    refund_id: str
    amount_cents: int
    currency: str
    status: str
    failure_code: str | None
    failure_message: str | None
    attempts: list[OperatorRefundAttemptResponse]
    completed_at: datetime | None


class OperatorNoteResponse(OpsModel):
    note_id: str
    author_id: str
    content: str
    created_at: datetime


class OperatorTicketDetailResponse(OperatorTicketSummaryResponse):
    reason: str
    order_item_id: str
    unit_price_cents: int
    review: OperatorReviewResponse | None
    shipment: OperatorShipmentResponse | None
    inspection: OperatorInspectionResponse | None
    refund: OperatorRefundResponse | None
    events: list[OperatorEventResponse]
    notes: list[OperatorNoteResponse]


class OperatorCommandResponse(OpsModel):
    operation: str
    ticket_no: str
    status: str
    assigned_operator_id: str | None
    ticket_version: int
    entity_id: str | None
    message: str


class ReviewRequest(BaseModel):
    notes: str = Field(default="", max_length=2000)


class RejectionRequest(BaseModel):
    notes: str = Field(min_length=1, max_length=2000)

    @field_validator("notes")
    @classmethod
    def notes_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("notes must not be blank")
        return value


class ShipmentRequest(BaseModel):
    carrier: str = Field(min_length=1, max_length=100)
    tracking_no: str = Field(min_length=1, max_length=128)

    @field_validator("carrier", "tracking_no")
    @classmethod
    def values_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be blank")
        return value


class InspectionCompletionRequest(BaseModel):
    result: Literal["PASSED", "FAILED"]
    notes: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def failed_inspection_requires_notes(self) -> "InspectionCompletionRequest":
        if self.result == "FAILED" and not self.notes.strip():
            raise ValueError("notes must not be blank when inspection fails")
        return self


class InternalNoteRequest(BaseModel):
    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("content must not be blank")
        return value
