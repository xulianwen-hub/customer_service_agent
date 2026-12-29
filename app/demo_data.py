"""The demo data of the simulated shop.

Both the seed script and the evaluation use it. All times are relative to the
moment the data is generated, so the data is the same whenever it is generated.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.models import LogisticsEvent, Operator, Order, OrderItem, Product, Tenant, User


def make_order(order_id: str, user_id: str, status: str, now: datetime) -> Order:
    delivered_at = now - timedelta(days=1) if status in {"DELIVERED", "COMPLETED"} else None
    return Order(
        order_id=order_id,
        user_id=user_id,
        status=status,
        ordered_at=now - timedelta(days=5),
        paid_at=now - timedelta(days=5) + timedelta(minutes=3),
        shipped_at=now - timedelta(days=3) if status != "PAID" else None,
        delivered_at=delivered_at,
        created_at=now,
        updated_at=now,
    )


def make_item(order_id: str, sku_id: str, title: str) -> OrderItem:
    return OrderItem(
        order_item_id=f"{order_id}-item-1",
        order_id=order_id,
        sku_id=sku_id,
        product_name_snapshot=title,
        quantity=1,
        unit_price_cents=19900,
        returned_quantity=0,
    )


def seed_demo_data(
    session_factory: Callable[[], Session], *, now: datetime | None = None
) -> None:
    """Write the demo users, products, orders and logistics events."""
    if now is None:
        now = datetime.now(UTC)
    with session_factory() as session:
        if session.get(Tenant, "demo") is None:
            session.add(
                Tenant(
                    tenant_id="demo",
                    display_name="演示商户",
                    is_active=True,
                    created_at=now,
                )
            )
            session.flush()
        session.add_all(
            [
                User(user_id="demo-user-a", display_name="演示用户 A", created_at=now),
                User(user_id="demo-user-b", display_name="演示用户 B", created_at=now),
                Operator(
                    operator_id="demo-operator-1",
                    display_name="演示客服",
                    role="AFTER_SALES_AGENT",
                    is_active=True,
                    created_at=now,
                ),
                Operator(
                    operator_id="demo-supervisor",
                    display_name="演示主管",
                    role="SUPERVISOR",
                    is_active=True,
                    created_at=now,
                ),
                Product(
                    sku_id="SKU-EAR-001",
                    title="降噪蓝牙耳机",
                    category="数码",
                    supports_7_day_return=True,
                    after_sales_window_days=7,
                    is_active=True,
                ),
                Product(
                    sku_id="SKU-CUSTOM-001",
                    title="定制刻字耳机",
                    category="定制商品",
                    supports_7_day_return=False,
                    after_sales_window_days=7,
                    is_active=True,
                ),
            ]
        )
        # Rows reference each other by foreign key, so flush parents before children.
        session.flush()
        orders = [
            make_order("demo-order-return", "demo-user-a", "DELIVERED", now),
            make_order("demo-order-shipping", "demo-user-a", "SHIPPED", now),
            make_order("demo-order-other", "demo-user-b", "DELIVERED", now),
        ]
        session.add_all(orders)
        session.flush()
        session.add_all(
            [
                make_item("demo-order-return", "SKU-EAR-001", "降噪蓝牙耳机"),
                make_item("demo-order-shipping", "SKU-EAR-001", "降噪蓝牙耳机"),
                make_item("demo-order-other", "SKU-EAR-001", "降噪蓝牙耳机"),
                LogisticsEvent(
                    event_id="demo-event-shipping-1",
                    order_id="demo-order-shipping",
                    status="STALLED",
                    location="苏州转运中心",
                    description="模拟物流异常：超过 48 小时未更新",
                    occurred_at=now - timedelta(days=2),
                ),
                LogisticsEvent(
                    event_id="demo-event-return-1",
                    order_id="demo-order-return",
                    status="DELIVERED",
                    location="苏州",
                    description="模拟物流状态：已签收",
                    occurred_at=now - timedelta(days=1),
                ),
            ]
        )
        session.commit()
