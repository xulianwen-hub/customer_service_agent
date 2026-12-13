import pytest
from sqlalchemy import func, select

from app.models import AfterSalesTicket
from app.services.exceptions import AfterSalesRejectedError, IdempotencyConflictError
from app.services.fingerprint import build_return_fingerprint
from app.services.local_commerce import LocalCommerceService
from tests.unit.factories import add_active_ticket, add_order

pytestmark = pytest.mark.usefixtures("seed_base")


def create_ticket(service: LocalCommerceService, *, key: str, reason: str):
    fingerprint = build_return_fingerprint(
        user_id="user-a",
        order_id="order-1",
        order_item_id="order-1-item-1",
        quantity=1,
        reason=reason,
    )
    return service.create_return_ticket(
        user_id="user-a",
        order_id="order-1",
        order_item_id="order-1-item-1",
        quantity=1,
        reason=reason,
        idempotency_key=key,
        request_fingerprint=fingerprint,
    )


def test_same_idempotency_key_returns_original_ticket(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory)
    first = create_ticket(service, key="key-1", reason="音质不符合预期")
    second = create_ticket(service, key="key-1", reason="音质不符合预期")
    assert second.ticket_id == first.ticket_id
    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(AfterSalesTicket))
    assert count == 1


def test_same_key_with_different_payload_returns_conflict(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory)
    create_ticket(service, key="key-1", reason="音质不符合预期")
    with pytest.raises(IdempotencyConflictError):
        create_ticket(service, key="key-1", reason="商品损坏")


def test_eligibility_is_rechecked_when_creating_ticket(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory)
    initial = service.check_return_eligibility(
        user_id="user-a", order_id="order-1", order_item_id=item_id, quantity=1
    )
    assert initial.eligible is True
    add_active_ticket(session_factory, order_item_id=item_id, quantity=2)
    with pytest.raises(AfterSalesRejectedError) as error:
        create_ticket(service, key="key-new", reason="音质不符合预期")
    assert error.value.eligibility.code == "ACTIVE_TICKET_EXISTS"
