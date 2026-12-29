from datetime import timedelta

import pytest

from app.services.exceptions import OrderNotFoundError
from app.services.local_commerce import LocalCommerceService
from tests.unit.factories import NOW, add_logistics_event, add_order

pytestmark = pytest.mark.usefixtures("seed_base")


def test_user_can_list_own_orders(service: LocalCommerceService, session_factory) -> None:
    add_order(session_factory, order_id="order-a", user_id="user-a")
    add_order(session_factory, order_id="order-b", user_id="user-b")
    orders = service.list_orders(user_id="user-a")
    assert [order.order_id for order in orders] == ["order-a"]
    assert orders[0].total_quantity == 2
    assert orders[0].items[0].order_item_id == "order-a-item-1"


def test_user_cannot_read_other_users_order(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory, order_id="order-b", user_id="user-b")
    with pytest.raises(OrderNotFoundError):
        service.get_order(user_id="user-a", order_id="order-b")


def test_logistics_requires_order_ownership(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory, order_id="order-b", user_id="user-b")
    with pytest.raises(OrderNotFoundError):
        service.get_logistics(user_id="user-a", order_id="order-b")


def test_logistics_returns_latest_status(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory)
    add_logistics_event(
        session_factory, event_id="event-1", status="SHIPPED", occurred_at=NOW - timedelta(days=2)
    )
    add_logistics_event(
        session_factory, event_id="event-2", status="STALLED", occurred_at=NOW - timedelta(days=1)
    )
    result = service.get_logistics(user_id="user-a", order_id="order-1")
    assert result.current_status == "STALLED"
    assert len(result.events) == 2
