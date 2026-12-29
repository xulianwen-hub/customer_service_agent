from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LogisticsEvent, Order, OrderItem
from app.schemas.commerce import (
    LogisticsDetail,
    LogisticsEventDetail,
    OrderDetail,
    OrderItemDetail,
    OrderSummary,
    OrderSummaryItem,
)
from app.services.exceptions import OrderNotFoundError
from app.services.handoffs import HandoffService
from app.services.return_tickets import ReturnTicketService


class LocalCommerceService(ReturnTicketService, HandoffService):
    @staticmethod
    def _find_order(session: Session, user_id: str, order_id: str) -> Order:
        order = session.scalar(
            select(Order).where(Order.order_id == order_id, Order.user_id == user_id)
        )
        if order is None:
            raise OrderNotFoundError("Order was not found for the current user")
        return order

    @staticmethod
    def _item_detail(item: OrderItem) -> OrderItemDetail:
        return OrderItemDetail(
            order_item_id=item.order_item_id,
            sku_id=item.sku_id,
            product_name=item.product_name_snapshot,
            quantity=item.quantity,
            unit_price_cents=item.unit_price_cents,
            returned_quantity=item.returned_quantity,
        )

    def list_orders(self, *, user_id: str) -> list[OrderSummary]:
        with self._session_factory() as session:
            orders = list(
                session.scalars(
                    select(Order).where(Order.user_id == user_id).order_by(Order.ordered_at.desc())
                )
            )
            if not orders:
                return []
            order_ids = [order.order_id for order in orders]
            items = list(
                session.scalars(select(OrderItem).where(OrderItem.order_id.in_(order_ids)))
            )
            items_by_order: dict[str, list[OrderItem]] = {order_id: [] for order_id in order_ids}
            for item in items:
                items_by_order[item.order_id].append(item)
            return [
                OrderSummary(
                    order_id=order.order_id,
                    status=order.status,
                    ordered_at=order.ordered_at,
                    item_count=len(items_by_order[order.order_id]),
                    total_quantity=sum(
                        item.quantity for item in items_by_order[order.order_id]
                    ),
                    items=tuple(
                        OrderSummaryItem(
                            order_item_id=item.order_item_id,
                            product_name=item.product_name_snapshot,
                            quantity=item.quantity,
                        )
                        for item in items_by_order[order.order_id]
                    ),
                )
                for order in orders
            ]

    def get_order(self, *, user_id: str, order_id: str) -> OrderDetail:
        with self._session_factory() as session:
            order = self._find_order(session, user_id, order_id)
            items = list(
                session.scalars(
                    select(OrderItem)
                    .where(OrderItem.order_id == order_id)
                    .order_by(OrderItem.order_item_id)
                )
            )
            return OrderDetail(
                order_id=order.order_id,
                user_id=order.user_id,
                status=order.status,
                ordered_at=order.ordered_at,
                paid_at=order.paid_at,
                shipped_at=order.shipped_at,
                delivered_at=order.delivered_at,
                items=tuple(self._item_detail(item) for item in items),
            )

    def get_logistics(self, *, user_id: str, order_id: str) -> LogisticsDetail:
        with self._session_factory() as session:
            self._find_order(session, user_id, order_id)
            events = list(
                session.scalars(
                    select(LogisticsEvent)
                    .where(LogisticsEvent.order_id == order_id)
                    .order_by(LogisticsEvent.occurred_at.desc())
                )
            )
            details = tuple(
                LogisticsEventDetail(
                    status=event.status,
                    location=event.location,
                    description=event.description,
                    occurred_at=event.occurred_at,
                )
                for event in events
            )
            return LogisticsDetail(
                order_id=order_id,
                current_status=events[0].status if events else "UNKNOWN",
                events=details,
            )
