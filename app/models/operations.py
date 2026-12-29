from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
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


class Operator(Base):
    __tablename__ = "operators"
    __table_args__ = (
        Index("ix_operators_tenant", "tenant_id"),
        Index("ix_operators_email", "email", unique=True),
        CheckConstraint(
            "role IN ('AFTER_SALES_AGENT', 'SUPERVISOR')",
            name="ck_operators_role",
        ),
    )

    operator_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.tenant_id"),
        server_default="demo",
    )
    display_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(String(32))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class AfterSalesReview(Base):
    __tablename__ = "after_sales_reviews"
    __table_args__ = (
        UniqueConstraint("ticket_id", name="uq_after_sales_reviews_ticket"),
        CheckConstraint(
            "decision IN ('APPROVED', 'REJECTED')",
            name="ck_after_sales_reviews_decision",
        ),
    )

    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("after_sales_tickets.ticket_id")
    )
    decision: Mapped[str] = mapped_column(String(32))
    notes: Mapped[str] = mapped_column(Text)
    reviewer_id: Mapped[str] = mapped_column(ForeignKey("operators.operator_id"))
    reviewed_at: Mapped[datetime] = mapped_column(UTCDateTime)


class AfterSalesNote(Base):
    __tablename__ = "after_sales_notes"
    __table_args__ = (
        Index("ix_after_sales_notes_ticket_time", "ticket_id", "created_at"),
    )

    note_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("after_sales_tickets.ticket_id")
    )
    author_id: Mapped[str] = mapped_column(ForeignKey("operators.operator_id"))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class OperatorCommandRecord(Base):
    __tablename__ = "operator_command_records"
    __table_args__ = (
        UniqueConstraint(
            "operator_id",
            "idempotency_key",
            name="uq_operator_commands_operator_key",
        ),
        CheckConstraint(
            "status IN ('STARTED', 'COMPLETED')",
            name="ck_operator_commands_status",
        ),
    )

    command_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    operator_id: Mapped[str] = mapped_column(ForeignKey("operators.operator_id"))
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("after_sales_tickets.ticket_id")
    )
    operation: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32))
    response_payload: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class RefundAttempt(Base):
    __tablename__ = "refund_attempts"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_refund_attempts_key"),
        UniqueConstraint(
            "refund_id",
            "attempt_number",
            name="uq_refund_attempts_number",
        ),
        CheckConstraint(
            "status IN ('PROCESSING', 'SUCCEEDED', 'FAILED')",
            name="ck_refund_attempts_status",
        ),
        CheckConstraint("attempt_number > 0", name="ck_refund_attempts_number_positive"),
    )

    attempt_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    refund_id: Mapped[str] = mapped_column(ForeignKey("refund_records.refund_id"))
    command_id: Mapped[str | None] = mapped_column(
        ForeignKey("operator_command_records.command_id"),
        nullable=True,
    )
    attempt_number: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32))
    provider_refund_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
