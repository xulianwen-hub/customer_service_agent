from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_tenant", "tenant_id"),
        Index("ix_users_email", "email", unique=True),
    )
    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.tenant_id"),
        server_default="demo",
    )
    display_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Product(Base):
    __tablename__ = "products"
    sku_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(100))
    supports_7_day_return: Mapped[bool] = mapped_column(Boolean)
    after_sales_window_days: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (Index("ix_orders_user_created", "user_id", "ordered_at"),)
    order_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"))
    status: Mapped[str] = mapped_column(String(32))
    ordered_at: Mapped[datetime] = mapped_column(UTCDateTime)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    shipped_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)


class OrderItem(Base):
    __tablename__ = "order_items"
    order_item_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"))
    sku_id: Mapped[str] = mapped_column(ForeignKey("products.sku_id"))
    product_name_snapshot: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price_cents: Mapped[int] = mapped_column(Integer)
    returned_quantity: Mapped[int] = mapped_column(Integer, default=0)


class LogisticsEvent(Base):
    __tablename__ = "logistics_events"
    __table_args__ = (Index("ix_logistics_order_time", "order_id", "occurred_at"),)
    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"))
    status: Mapped[str] = mapped_column(String(32))
    location: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)


class AfterSalesTicket(Base):
    __tablename__ = "after_sales_tickets"
    __table_args__ = (
        Index("ix_after_sales_item_status", "order_item_id", "status"),
        Index(
            "ix_after_sales_ticket_assignment",
            "assigned_operator_id",
            "status",
        ),
        Index("ix_after_sales_tickets_tenant_status", "tenant_id", "status"),
    )
    ticket_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_no: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.tenant_id"),
        server_default="demo",
    )
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"))
    order_item_id: Mapped[str] = mapped_column(ForeignKey("order_items.order_item_id"))
    ticket_type: Mapped[str] = mapped_column(String(32), default="RETURN")
    reason: Mapped[str] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default="PENDING_REVIEW")
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    policy_version: Mapped[str] = mapped_column(
        String(64),
        server_default="returns-2026.1",
    )
    assigned_operator_id: Mapped[str | None] = mapped_column(
        ForeignKey("operators.operator_id"),
        nullable=True,
    )
    assigned_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    version_id: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)
    __mapper_args__ = {"version_id_col": version_id}


class HandoffRequest(Base):
    """A request for a human agent to take over a conversation."""

    __tablename__ = "handoff_requests"
    __table_args__ = (Index("ix_handoff_requests_tenant", "tenant_id"),)
    request_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    request_no: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.tenant_id"),
        server_default="demo",
    )
    thread_id: Mapped[str] = mapped_column(String(128))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="PENDING")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
