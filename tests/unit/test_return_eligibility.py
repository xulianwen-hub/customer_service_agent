import pytest

from app.services.exceptions import OrderNotFoundError
from app.services.local_commerce import LocalCommerceService
from tests.unit.factories import add_active_ticket, add_order

pytestmark = pytest.mark.usefixtures("seed_base")


def test_return_is_allowed_within_valid_period(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory, delivered_days_ago=1)
    result = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=1
    )
    assert result.eligible is True
    assert result.code == "ELIGIBLE"
    assert result.max_returnable_quantity == 2


def test_return_is_rejected_after_window_expires(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory, delivered_days_ago=8)
    result = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=1
    )
    assert result.eligible is False
    assert result.code == "RETURN_WINDOW_EXPIRED"


def test_non_returnable_product_is_rejected(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory, sku_id="SKU-CUSTOM-001")
    result = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=1
    )
    assert result.code == "PRODUCT_NOT_RETURNABLE"


def test_quantity_cannot_exceed_returnable_amount(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory, quantity=2)
    result = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=3
    )
    assert result.code == "QUANTITY_EXCEEDED"


def test_order_status_must_allow_return(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory, status="PAID", delivered_days_ago=None)
    result = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=1
    )
    assert result.code == "ORDER_STATUS_NOT_ALLOWED"


def test_quantity_must_be_positive(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory)
    result = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=0
    )
    assert result.code == "INVALID_QUANTITY"


def test_missing_delivery_time_is_rejected(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory, delivered_days_ago=None)
    result = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=1
    )
    assert result.code == "DELIVERY_TIME_MISSING"


def test_return_check_requires_order_ownership(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory, order_id="order-b", user_id="user-b")
    with pytest.raises(OrderNotFoundError):
        service.check_return_eligibility(
            user_id="user-a", order_id="order-b", order_item_id=item_id, quantity=1
        )


def test_ticket_covering_all_items_blocks_new_application(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory)
    add_active_ticket(session_factory, order_item_id=item_id, quantity=2)
    result = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=1
    )
    assert result.code == "ACTIVE_TICKET_EXISTS"


def test_remaining_quantity_can_be_requested_while_ticket_is_open(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory)
    add_active_ticket(session_factory, order_item_id=item_id, quantity=1)
    result = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=1
    )
    assert result.eligible is True
    assert result.max_returnable_quantity == 1


def test_open_ticket_counts_against_returnable_quantity(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory)
    add_active_ticket(session_factory, order_item_id=item_id, quantity=1)
    result = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=2
    )
    assert result.code == "QUANTITY_EXCEEDED"
