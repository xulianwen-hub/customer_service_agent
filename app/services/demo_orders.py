"""Create a small, realistic order history for demo accounts only."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.models import LogisticsEvent, Order, OrderItem, Product, User
from app.services.exceptions import DemoDataUnavailableError


class DemoOrderService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        clock: Clock,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock

    def ensure_orders(self, *, user_id: str) -> bool:
        """Provision demo orders once; never add a second copy for the same user."""
        with self._session_factory() as session:
            with session.begin():
                user = session.get(User, user_id)
                if user is None:
                    return False
                existing = session.scalar(
                    select(Order.order_id)
                    .where(Order.user_id == user_id)
                    .limit(1)
                )
                if existing is not None:
                    return False

                products = list(
                    session.scalars(
                        select(Product)
                        .where(Product.is_active.is_(True))
                        .order_by(Product.sku_id.asc())
                    )
                )
                returnable = next(
                    (product for product in products if product.supports_7_day_return),
                    None,
                )
                if returnable is None:
                    raise DemoDataUnavailableError(
                        "Demo products are not available; run scripts/seed.py first"
                    )
                shipping_product = next(
                    (
                        product
                        for product in products
                        if product.sku_id != returnable.sku_id
                    ),
                    returnable,
                )

                now = self._clock.now()
                order_ids = [
                    f"DEMO-{now:%Y%m%d}-{uuid4().hex[:8].upper()}"
                    for _ in range(2)
                ]
                delivered_at = now - timedelta(days=1)
                shipped_at = now - timedelta(days=2)
                orders = [
                    Order(
                        order_id=order_ids[0],
                        user_id=user_id,
                        status="DELIVERED",
                        ordered_at=now - timedelta(days=5),
                        paid_at=now - timedelta(days=5) + timedelta(minutes=3),
                        shipped_at=now - timedelta(days=4),
                        delivered_at=delivered_at,
                        created_at=now,
                        updated_at=now,
                    ),
                    Order(
                        order_id=order_ids[1],
                        user_id=user_id,
                        status="SHIPPED",
                        ordered_at=now - timedelta(days=3),
                        paid_at=now - timedelta(days=3) + timedelta(minutes=3),
                        shipped_at=shipped_at,
                        delivered_at=None,
                        created_at=now,
                        updated_at=now,
                    ),
                ]
                items = [
                    OrderItem(
                        order_item_id=f"{order_ids[0]}-item-1",
                        order_id=order_ids[0],
                        sku_id=returnable.sku_id,
                        product_name_snapshot=returnable.title,
                        quantity=1,
                        unit_price_cents=19900,
                        returned_quantity=0,
                    ),
                    OrderItem(
                        order_item_id=f"{order_ids[1]}-item-1",
                        order_id=order_ids[1],
                        sku_id=shipping_product.sku_id,
                        product_name_snapshot=shipping_product.title,
                        quantity=1,
                        unit_price_cents=19900,
                        returned_quantity=0,
                    ),
                ]
                logistics = [
                    LogisticsEvent(
                        event_id=f"{order_ids[0]}-event-1",
                        order_id=order_ids[0],
                        status="DELIVERED",
                        location="苏州",
                        description="演示订单已签收",
                        occurred_at=delivered_at,
                    ),
                    LogisticsEvent(
                        event_id=f"{order_ids[1]}-event-1",
                        order_id=order_ids[1],
                        status="STALLED",
                        location="苏州转运中心",
                        description="演示包裹超过 48 小时未更新",
                        occurred_at=now - timedelta(days=1),
                    ),
                ]
                session.add_all(orders)
                session.flush()
                session.add_all(items)
                session.flush()
                session.add_all(logistics)
                return True
