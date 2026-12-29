import pytest
from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError

from app.domain.after_sales import (
    AfterSalesAction,
    AfterSalesActorType,
    AfterSalesStatus,
    TransitionAudit,
)
from app.models import AfterSalesEvent, AfterSalesTicket
from app.services.after_sales_workflow import apply_after_sales_transition
from app.services.exceptions import InvalidAfterSalesTransitionError
from app.services.fingerprint import build_return_fingerprint
from app.services.local_commerce import LocalCommerceService
from tests.conftest import NOW
from tests.unit.factories import add_active_ticket, add_order

pytestmark = pytest.mark.usefixtures("seed_base")


def test_submission_writes_the_initial_audit_event(
    service: LocalCommerceService, session_factory
) -> None:
    item_id = add_order(session_factory)
    reason = "商品不符合预期"
    fingerprint = build_return_fingerprint(
        user_id="user-a",
        order_id="order-1",
        order_item_id=item_id,
        quantity=1,
        reason=reason,
    )
    ticket = service.create_return_ticket(
        user_id="user-a",
        order_id="order-1",
        order_item_id=item_id,
        quantity=1,
        reason=reason,
        idempotency_key=fingerprint,
        request_fingerprint=fingerprint,
    )

    with session_factory() as session:
        event = session.scalar(
            select(AfterSalesEvent).where(
                AfterSalesEvent.ticket_id == ticket.ticket_id
            )
        )
        stored_ticket = session.get(AfterSalesTicket, ticket.ticket_id)

    assert event is not None
    assert event.event_type == AfterSalesAction.SUBMIT_RETURN.value
    assert event.from_status is None
    assert event.to_status == AfterSalesStatus.PENDING_REVIEW.value
    assert event.actor_type == AfterSalesActorType.USER.value
    assert event.actor_id == "user-a"
    assert event.details == {"quantity": 1}
    assert event.occurred_at == NOW
    assert stored_ticket is not None
    assert stored_ticket.tenant_id == "demo"
    assert stored_ticket.policy_version == "returns-2026.1"


def test_legal_transition_updates_timestamps_and_appends_audit(
    session_factory,
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)
    with session_factory() as session:
        ticket = session.get(AfterSalesTicket, "ticket-existing")
        assert ticket is not None
        target = apply_after_sales_transition(
            session,
            ticket,
            AfterSalesAction.APPROVE,
            occurred_at=NOW,
            audit=TransitionAudit(
                actor_type=AfterSalesActorType.OPERATOR,
                actor_id="operator-7",
                details={"note": "description matches"},
            ),
        )
        session.commit()

    assert target is AfterSalesStatus.APPROVED_AWAITING_SHIPMENT
    with session_factory() as session:
        updated = session.get(AfterSalesTicket, "ticket-existing")
        event = session.scalar(select(AfterSalesEvent))

    assert updated is not None
    assert updated.status == "APPROVED_AWAITING_SHIPMENT"
    assert updated.approved_at == NOW
    assert updated.updated_at == NOW
    assert event is not None
    assert event.from_status == "PENDING_REVIEW"
    assert event.to_status == "APPROVED_AWAITING_SHIPMENT"
    assert event.event_type == "APPROVE"
    assert event.actor_id == "operator-7"
    assert event.details == {"note": "description matches"}


def test_illegal_transition_changes_no_state_or_audit(
    session_factory,
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)
    with session_factory() as session:
        ticket = session.get(AfterSalesTicket, "ticket-existing")
        assert ticket is not None
        with pytest.raises(InvalidAfterSalesTransitionError):
            apply_after_sales_transition(
                session,
                ticket,
                AfterSalesAction.REGISTER_SHIPMENT,
                occurred_at=NOW,
                audit=TransitionAudit(
                    actor_type=AfterSalesActorType.OPERATOR,
                    actor_id="operator-7",
                    details={},
                ),
            )
        session.rollback()

    with session_factory() as session:
        unchanged = session.get(AfterSalesTicket, "ticket-existing")
        events = list(session.scalars(select(AfterSalesEvent)))

    assert unchanged is not None
    assert unchanged.status == "PENDING_REVIEW"
    assert unchanged.approved_at is None
    assert events == []


def test_stale_transition_is_rolled_back_by_optimistic_lock(
    session_factory,
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)
    audit = TransitionAudit(
        actor_type=AfterSalesActorType.OPERATOR,
        actor_id="operator-7",
        details={},
    )

    with session_factory() as first, session_factory() as stale:
        first_ticket = first.get(AfterSalesTicket, "ticket-existing")
        stale_ticket = stale.get(AfterSalesTicket, "ticket-existing")
        assert first_ticket is not None
        assert stale_ticket is not None
        apply_after_sales_transition(
            first,
            first_ticket,
            AfterSalesAction.APPROVE,
            occurred_at=NOW,
            audit=audit,
        )
        first.commit()
        apply_after_sales_transition(
            stale,
            stale_ticket,
            AfterSalesAction.APPROVE,
            occurred_at=NOW,
            audit=audit,
        )
        with pytest.raises(StaleDataError):
            stale.commit()
        stale.rollback()

    with session_factory() as session:
        ticket = session.get(AfterSalesTicket, "ticket-existing")
        events = list(session.scalars(select(AfterSalesEvent)))

    assert ticket is not None
    assert ticket.status == "APPROVED_AWAITING_SHIPMENT"
    assert ticket.version_id == 2
    assert len(events) == 1
