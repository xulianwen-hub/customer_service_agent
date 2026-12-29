import pytest
from sqlalchemy import select

from app.domain.after_sales import AfterSalesAction, AfterSalesActorType, TransitionAudit
from app.models import (
    AfterSalesEvent,
    AfterSalesTicket,
    RefundRecord,
    ReturnShipment,
)
from app.services.after_sales_workflow import apply_after_sales_transition
from app.services.exceptions import AfterSalesNotFoundError, ReturnCannotBeCancelledError
from app.services.local_commerce import LocalCommerceService
from tests.conftest import NOW
from tests.unit.factories import add_active_ticket, add_order

pytestmark = pytest.mark.usefixtures("seed_base")


def test_user_lists_only_their_own_return_with_a_deterministic_next_action(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)

    own = service.list_return_tickets(user_id="user-a")
    other = service.list_return_tickets(user_id="user-b")

    assert len(own) == 1
    assert own[0].ticket_no == "NO-ticket-existing"
    assert own[0].status_label == "待审核"
    assert "撤销" in own[0].next_action
    assert own[0].can_cancel is True
    assert other == []


def test_return_detail_includes_shipment_refund_and_public_timeline(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)
    with session_factory() as session:
        session.add(
            RefundRecord(
                refund_id="refund-1",
                ticket_id="ticket-existing",
                amount_cents=19900,
                currency="CNY",
                status="FAILED",
                idempotency_key="refund-key",
                failure_code="CHANNEL_REJECTED",
                failure_message="支付渠道拒绝了本次退款",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.add(
            ReturnShipment(
                shipment_id="shipment-1",
                ticket_id="ticket-existing",
                carrier="SF",
                tracking_no="SF123",
                status="RECEIVED",
                idempotency_key="shipment-key",
                shipped_at=NOW,
                received_at=NOW,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.add(
            AfterSalesEvent(
                event_id="event-1",
                ticket_id="ticket-existing",
                event_type=AfterSalesAction.SUBMIT_RETURN.value,
                from_status=None,
                to_status="PENDING_REVIEW",
                actor_type=AfterSalesActorType.USER.value,
                actor_id="user-a",
                details={},
                occurred_at=NOW,
            )
        )
        session.commit()

    detail = service.get_return_ticket(
        user_id="user-a", ticket_no="NO-ticket-existing"
    )

    assert detail.refund is not None
    assert detail.refund.amount_cents == 19900
    assert detail.refund.failure_reason == "支付渠道拒绝了本次退款"
    assert detail.shipment is not None
    assert detail.shipment.tracking_no == "SF123"
    assert detail.timeline[0].label == "已提交退货申请"


def test_another_user_cannot_query_or_cancel_the_ticket(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)

    with pytest.raises(AfterSalesNotFoundError):
        service.get_return_ticket(
            user_id="user-b", ticket_no="NO-ticket-existing"
        )
    with pytest.raises(AfterSalesNotFoundError):
        service.cancel_return_ticket(
            user_id="user-b", ticket_no="NO-ticket-existing"
        )


def test_cancel_uses_an_audited_transition_and_is_idempotent(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)

    first = service.cancel_return_ticket(
        user_id="user-a", ticket_no="NO-ticket-existing"
    )
    duplicate = service.cancel_return_ticket(
        user_id="user-a", ticket_no="NO-ticket-existing"
    )

    assert first.status == "CANCELLED"
    assert first.can_cancel is False
    assert duplicate.status == "CANCELLED"
    with session_factory() as session:
        ticket = session.get(AfterSalesTicket, "ticket-existing")
        events = list(
            session.scalars(
                select(AfterSalesEvent).where(
                    AfterSalesEvent.ticket_id == "ticket-existing"
                )
            )
        )
    assert ticket is not None
    assert ticket.cancelled_at == NOW
    assert len(events) == 1
    assert events[0].event_type == AfterSalesAction.CANCEL.value
    assert events[0].actor_type == AfterSalesActorType.USER.value
    assert events[0].actor_id == "user-a"


def test_ticket_cannot_be_cancelled_after_return_shipment_starts(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)
    audit = TransitionAudit(
        actor_type=AfterSalesActorType.OPERATOR,
        actor_id="operator-1",
        details={},
    )
    with session_factory() as session:
        ticket = session.get(AfterSalesTicket, "ticket-existing")
        assert ticket is not None
        apply_after_sales_transition(
            session,
            ticket,
            AfterSalesAction.APPROVE,
            occurred_at=NOW,
            audit=audit,
        )
        apply_after_sales_transition(
            session,
            ticket,
            AfterSalesAction.REGISTER_SHIPMENT,
            occurred_at=NOW,
            audit=audit,
        )
        session.commit()

    with pytest.raises(ReturnCannotBeCancelledError):
        service.cancel_return_ticket(
            user_id="user-a", ticket_no="NO-ticket-existing"
        )
