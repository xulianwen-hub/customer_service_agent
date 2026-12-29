import pytest

from app.integrations.contracts import (
    ExternalRefundStatus,
    ExternalShipmentStatus,
    IntegrationIdempotencyConflictError,
    RefundCommand,
    ReturnShipmentRegistration,
)
from app.integrations.local_adapters import (
    LocalOrderAdapter,
    LocalPaymentAdapter,
    LocalReturnLogisticsAdapter,
)
from tests.unit.factories import add_order


def refund_command(**overrides) -> RefundCommand:
    values = {
        "ticket_id": "ticket-1",
        "order_id": "order-1",
        "refund_id": "refund-1",
        "amount_cents": 19900,
        "currency": "CNY",
        "idempotency_key": "refund-1",
    }
    values.update(overrides)
    return RefundCommand(**values)


def test_refund_command_requires_positive_money() -> None:
    with pytest.raises(ValueError, match="positive"):
        refund_command(amount_cents=0)


def test_refund_command_requires_an_idempotency_key() -> None:
    with pytest.raises(ValueError, match="idempotency_key"):
        refund_command(idempotency_key=" ")


def test_refund_command_requires_iso_currency_shape() -> None:
    with pytest.raises(ValueError, match="three-letter"):
        refund_command(currency="CN")


def test_shipment_registration_requires_traceable_ids() -> None:
    with pytest.raises(ValueError, match="ticket_id"):
        ReturnShipmentRegistration(
            ticket_id="",
            order_id="order-1",
            user_id="user-a",
            idempotency_key="shipment-1",
        )


def test_local_payment_adapter_is_idempotent_and_rejects_key_reuse() -> None:
    adapter = LocalPaymentAdapter()
    command = refund_command()

    first = adapter.create_refund(command)
    duplicate = adapter.create_refund(command)

    assert duplicate == first
    assert first.status is ExternalRefundStatus.SUCCEEDED
    assert first.provider_refund_id is not None
    assert adapter.get_refund(provider_refund_id=first.provider_refund_id) == first
    with pytest.raises(IntegrationIdempotencyConflictError):
        adapter.create_refund(refund_command(amount_cents=19800))


def test_local_logistics_adapter_returns_a_queryable_shipment() -> None:
    adapter = LocalReturnLogisticsAdapter()
    command = ReturnShipmentRegistration(
        ticket_id="ticket-1",
        order_id="order-1",
        user_id="user-a",
        idempotency_key="shipment-1",
    )

    receipt = adapter.register_return_shipment(command)
    tracking = adapter.get_return_tracking(
        carrier=receipt.carrier,
        tracking_no=receipt.tracking_no,
    )

    assert receipt.status is ExternalShipmentStatus.CREATED
    assert adapter.register_return_shipment(command) == receipt
    assert tracking.provider_shipment_id == receipt.provider_shipment_id
    assert tracking.events[0].status is ExternalShipmentStatus.CREATED


@pytest.mark.usefixtures("seed_base")
def test_local_order_adapter_preserves_owner_scope(session_factory) -> None:
    add_order(session_factory)
    adapter = LocalOrderAdapter(session_factory)

    order = adapter.get_order(user_id="user-a", order_id="order-1")

    assert order.user_id == "user-a"
    assert order.items[0].order_item_id == "order-1-item-1"
    assert len(adapter.list_orders(user_id="user-a")) == 1
    assert adapter.list_orders(user_id="user-b") == []
