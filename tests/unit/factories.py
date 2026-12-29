from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from app.models import AfterSalesTicket, LogisticsEvent, Order, OrderItem

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def add_order(
    session_factory: sessionmaker[Session],
    *,
    order_id: str = "order-1",
    user_id: str = "user-a",
    sku_id: str = "SKU-EAR-001",
    status: str = "DELIVERED",
    delivered_days_ago: int | None = 1,
    quantity: int = 2,
    returned_quantity: int = 0,
) -> str:
    delivered_at = (
        NOW - timedelta(days=delivered_days_ago)
        if delivered_days_ago is not None
        else None
    )
    order_item_id = f"{order_id}-item-1"
    with session_factory() as session:
        session.add(
            Order(
                order_id=order_id,
                user_id=user_id,
                status=status,
                ordered_at=NOW - timedelta(days=10),
                paid_at=NOW - timedelta(days=9),
                shipped_at=NOW - timedelta(days=5),
                delivered_at=delivered_at,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.add(
            OrderItem(
                order_item_id=order_item_id,
                order_id=order_id,
                sku_id=sku_id,
                product_name_snapshot=f"Product {sku_id}",
                quantity=quantity,
                unit_price_cents=19900,
                returned_quantity=returned_quantity,
            )
        )
        session.commit()
    return order_item_id


def add_logistics_event(
    session_factory: sessionmaker[Session],
    *,
    event_id: str,
    order_id: str = "order-1",
    status: str,
    occurred_at: datetime,
) -> None:
    with session_factory() as session:
        session.add(
            LogisticsEvent(
                event_id=event_id,
                order_id=order_id,
                status=status,
                location="苏州转运中心",
                description="模拟物流轨迹",
                occurred_at=occurred_at,
            )
        )
        session.commit()


def add_active_ticket(
    session_factory: sessionmaker[Session],
    *,
    order_item_id: str = "order-1-item-1",
    order_id: str = "order-1",
    ticket_id: str = "ticket-existing",
    idempotency_key: str = "existing-key",
    quantity: int = 1,
    user_id: str = "user-a",
    tenant_id: str = "demo",
    status: str = "PENDING_REVIEW",
) -> None:
    with session_factory() as session:
        session.add(
            AfterSalesTicket(
                ticket_id=ticket_id,
                ticket_no=f"NO-{ticket_id}",
                user_id=user_id,
                tenant_id=tenant_id,
                order_id=order_id,
                order_item_id=order_item_id,
                ticket_type="RETURN",
                reason="已有售后申请",
                quantity=quantity,
                status=status,
                idempotency_key=idempotency_key,
                request_fingerprint="f" * 64,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.commit()
