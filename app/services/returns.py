from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.models import AfterSalesTicket, Order, OrderItem, Product
from app.schemas.commerce import ReturnEligibility
from app.services.exceptions import OrderItemNotFoundError, OrderNotFoundError

ACTIVE_TICKET_STATUSES = ("PENDING_REVIEW", "APPROVED")
RETURNABLE_ORDER_STATUSES = {"DELIVERED", "COMPLETED"}


class ReturnEligibilityService:
    def __init__(self, session_factory: sessionmaker[Session], clock: Clock) -> None:
        self._session_factory = session_factory
        self._clock = clock

    def _load_return_context(
        self, session: Session, user_id: str, order_id: str, order_item_id: str
    ) -> tuple[Order, OrderItem, Product]:
        order = session.scalar(
            select(Order).where(Order.order_id == order_id, Order.user_id == user_id)
        )
        if order is None:
            raise OrderNotFoundError("Order was not found for the current user")
        item = session.get(OrderItem, order_item_id)
        if item is None or item.order_id != order_id:
            raise OrderItemNotFoundError("Order item was not found in the order")
        product = session.get(Product, item.sku_id)
        if product is None:
            raise OrderItemNotFoundError("Product for the order item was not found")
        return order, item, product

    def _check_eligibility(
        self,
        session: Session,
        *,
        user_id: str,
        order_id: str,
        order_item_id: str,
        quantity: int,
    ) -> ReturnEligibility:
        order, item, product = self._load_return_context(
            session, user_id, order_id, order_item_id
        )
        in_progress = session.scalar(
            select(func.coalesce(func.sum(AfterSalesTicket.quantity), 0)).where(
                AfterSalesTicket.order_item_id == order_item_id,
                AfterSalesTicket.status.in_(ACTIVE_TICKET_STATUSES),
            )
        )
        available = max(0, item.quantity - item.returned_quantity - in_progress)
        deadline = (
            order.delivered_at + timedelta(days=product.after_sales_window_days)
            if order.delivered_at is not None
            else None
        )
        if quantity <= 0:
            return self._result(
                False, "INVALID_QUANTITY", "退货数量必须大于零", available, deadline
            )
        if order.status not in RETURNABLE_ORDER_STATUSES:
            return self._result(
                False,
                "ORDER_STATUS_NOT_ALLOWED",
                "当前订单状态不支持退货",
                available,
                deadline,
            )
        if not product.supports_7_day_return:
            return self._result(
                False,
                "PRODUCT_NOT_RETURNABLE",
                "该商品不支持七天无理由退货",
                available,
                deadline,
            )
        if deadline is None:
            return self._result(
                False,
                "DELIVERY_TIME_MISSING",
                "订单缺少签收时间，无法校验售后期限",
                available,
                None,
            )
        if self._clock.now() > deadline:
            return self._result(
                False,
                "RETURN_WINDOW_EXPIRED",
                "已超过该商品的退货申请期限",
                available,
                deadline,
            )
        if in_progress and available == 0:
            return self._result(
                False,
                "ACTIVE_TICKET_EXISTS",
                "该商品已有处理中的售后工单",
                available,
                deadline,
            )
        if quantity > available:
            return self._result(
                False,
                "QUANTITY_EXCEEDED",
                "申请数量超过当前可退数量",
                available,
                deadline,
            )
        return self._result(
            True, "ELIGIBLE", "符合退货申请条件", available, deadline
        )

    @staticmethod
    def _result(
        eligible: bool, code: str, reason: str, maximum: int, deadline: datetime | None
    ) -> ReturnEligibility:
        return ReturnEligibility(eligible, code, reason, maximum, deadline)

    def check_return_eligibility(
        self, *, user_id: str, order_id: str, order_item_id: str, quantity: int
    ) -> ReturnEligibility:
        with self._session_factory() as session:
            return self._check_eligibility(
                session,
                user_id=user_id,
                order_id=order_id,
                order_item_id=order_item_id,
                quantity=quantity,
            )
