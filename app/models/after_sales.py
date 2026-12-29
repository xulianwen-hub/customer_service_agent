from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime


class AfterSalesEvent(Base):
    """An append-only audit record maintained by workflow services."""

    __tablename__ = "after_sales_events"
    __table_args__ = (
        Index("ix_after_sales_events_ticket_time", "ticket_id", "occurred_at"),
        CheckConstraint(
            "actor_type IN ('USER', 'OPERATOR', 'SYSTEM')",
            name="ck_after_sales_events_actor_type",
        ),
    )

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("after_sales_tickets.ticket_id")
    )
    event_type: Mapped[str] = mapped_column(String(32))
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32))
    actor_type: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[str] = mapped_column(String(128))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)


class ReturnShipment(Base):
    """The single reverse shipment associated with a return ticket."""

    __tablename__ = "return_shipments"
    __table_args__ = (
        UniqueConstraint("ticket_id", name="uq_return_shipments_ticket"),
        UniqueConstraint(
            "carrier", "tracking_no", name="uq_return_shipments_tracking"
        ),
        CheckConstraint(
            "status IN ('CREATED', 'IN_TRANSIT', 'RECEIVED', 'EXCEPTION', 'CANCELLED')",
            name="ck_return_shipments_status",
        ),
    )

    shipment_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("after_sales_tickets.ticket_id")
    )
    carrier: Mapped[str] = mapped_column(String(100))
    tracking_no: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), default="CREATED")
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    shipped_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    received_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)


class InspectionRecord(Base):
    """The warehouse decision that blocks or permits a refund."""

    __tablename__ = "inspection_records"
    __table_args__ = (
        UniqueConstraint("ticket_id", name="uq_inspection_records_ticket"),
        CheckConstraint(
            "result IN ('PASSED', 'FAILED')",
            name="ck_inspection_records_result",
        ),
    )

    inspection_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("after_sales_tickets.ticket_id")
    )
    result: Mapped[str] = mapped_column(String(32))
    notes: Mapped[str] = mapped_column(Text)
    inspector_id: Mapped[str] = mapped_column(String(128))
    inspected_at: Mapped[datetime] = mapped_column(UTCDateTime)


class RefundRecord(Base):
    """One logical refund, including retry and provider outcome state."""

    __tablename__ = "refund_records"
    __table_args__ = (
        UniqueConstraint("ticket_id", name="uq_refund_records_ticket"),
        CheckConstraint("amount_cents > 0", name="ck_refund_records_amount"),
        CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'SUCCEEDED', 'FAILED')",
            name="ck_refund_records_status",
        ),
    )

    refund_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("after_sales_tickets.ticket_id")
    )
    amount_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="CNY")
    status: Mapped[str] = mapped_column(String(32), default="PENDING")
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    provider_refund_id: Mapped[str | None] = mapped_column(
        String(128), unique=True, nullable=True
    )
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
