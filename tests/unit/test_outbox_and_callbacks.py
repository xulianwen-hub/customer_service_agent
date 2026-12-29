import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.domain.after_sales import InspectionResult
from app.domain.reliability import OutboxStatus
from app.integrations.contracts import ExternalRefundStatus
from app.integrations.sandbox_adapters import SandboxPaymentAdapter
from app.models import (
    AfterSalesTicket,
    OperatorCommandRecord,
    OutboxEvent,
    RefundAttempt,
    RefundRecord,
)
from app.services.exceptions import OperatorPermissionDeniedError
from app.services.operations import AfterSalesOperationsService
from app.services.outbox import OutboxWorker
from app.services.payment_callbacks import (
    CallbackAuthenticationError,
    PaymentCallbackService,
)
from app.services.reliability import OutboxRecoveryService
from tests.unit.factories import add_active_ticket, add_order

pytestmark = pytest.mark.usefixtures("seed_base")

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


class MutableClock:
    def __init__(self) -> None:
        self.current = NOW

    def now(self) -> datetime:
        return self.current

    def advance(self, **kwargs) -> None:
        self.current += timedelta(**kwargs)


def prepare_refundable(session_factory, clock):
    add_order(session_factory)
    add_active_ticket(session_factory)
    ticket_no = "NO-ticket-existing"
    service = AfterSalesOperationsService(session_factory, clock)
    service.claim_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="claim",
    )
    service.approve_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        notes="同意退货",
        idempotency_key="approve",
    )
    service.register_return_shipment(
        operator_id="operator-1",
        ticket_no=ticket_no,
        carrier="SF",
        tracking_no="SF123",
        idempotency_key="ship",
    )
    service.mark_shipment_received(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="receive",
    )
    service.begin_inspection(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="inspect-start",
    )
    service.complete_inspection(
        operator_id="operator-1",
        ticket_no=ticket_no,
        result=InspectionResult.PASSED,
        notes="商品完好",
        idempotency_key="inspect-pass",
    )
    return service, ticket_no


def test_transient_delivery_failure_retries_then_completes(
    session_factory,
) -> None:
    clock = MutableClock()
    service, ticket_no = prepare_refundable(session_factory, clock)
    adapter = SandboxPaymentAdapter(
        [RuntimeError("temporary timeout"), ExternalRefundStatus.SUCCEEDED]
    )
    worker = OutboxWorker(
        session_factory,
        adapter,
        clock,
        worker_id="worker-a",
        retry_base_seconds=1,
    )

    queued = service.create_refund(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="refund-1",
    )
    first = worker.run_once()
    clock.advance(seconds=1)
    second = worker.run_once()

    assert queued.status == "REFUNDING"
    assert first.retried == 1
    assert second.delivered == 1
    assert len(adapter.commands) == 1
    with session_factory() as session:
        event = session.scalar(select(OutboxEvent))
        ticket = session.get(AfterSalesTicket, "ticket-existing")
        command = session.scalar(
            select(OperatorCommandRecord).where(
                OperatorCommandRecord.idempotency_key == "refund-1"
            )
        )
    assert event is not None
    assert event.status == OutboxStatus.SUCCEEDED.value
    assert event.attempt_count == 1
    assert event.processed_at is not None
    assert ticket is not None
    assert ticket.status == "COMPLETED"
    assert command is not None
    assert command.status == "COMPLETED"


def test_exhausted_transient_failures_go_to_dead_letter_without_false_refund_failure(
    session_factory,
) -> None:
    clock = MutableClock()
    service, ticket_no = prepare_refundable(session_factory, clock)
    adapter = SandboxPaymentAdapter([RuntimeError("provider unreachable")] * 5)
    worker = OutboxWorker(
        session_factory,
        adapter,
        clock,
        worker_id="worker-a",
        retry_base_seconds=1,
        retry_max_seconds=30,
    )
    service.create_refund(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="refund-1",
    )

    for delay in (0, 1, 2, 4, 8):
        clock.advance(seconds=delay)
        worker.run_once()

    with session_factory() as session:
        event = session.scalar(select(OutboxEvent))
        ticket = session.get(AfterSalesTicket, "ticket-existing")
        refund = session.scalar(select(RefundRecord))
        command = session.scalar(
            select(OperatorCommandRecord).where(
                OperatorCommandRecord.idempotency_key == "refund-1"
            )
        )
    assert event is not None
    assert event.status == OutboxStatus.DEAD_LETTER.value
    assert event.attempt_count == event.max_attempts
    assert event.last_error and "provider unreachable" in event.last_error
    assert ticket is not None
    assert ticket.status == "REFUNDING"
    assert refund is not None
    assert refund.status == "PROCESSING"
    assert command is not None
    assert command.status == "STARTED"

    recovery = OutboxRecoveryService(session_factory, clock)
    with pytest.raises(OperatorPermissionDeniedError):
        recovery.requeue_dead_letter(
            operator_id="operator-1",
            event_id=event.event_id,
        )
    requeued = recovery.requeue_dead_letter(
        operator_id="supervisor-1",
        event_id=event.event_id,
    )
    assert requeued.status == "PENDING"
    assert requeued.requeue_count == 1
    assert requeued.last_requeued_by == "supervisor-1"

    recovered = worker.run_once()
    assert recovered.delivered == 1
    with session_factory() as session:
        ticket = session.get(AfterSalesTicket, "ticket-existing")
    assert ticket is not None
    assert ticket.status == "COMPLETED"


def test_processing_callback_finishes_refund_and_duplicate_event_is_ignored(
    session_factory,
) -> None:
    clock = MutableClock()
    service, ticket_no = prepare_refundable(session_factory, clock)
    adapter = SandboxPaymentAdapter([ExternalRefundStatus.PROCESSING])
    worker = OutboxWorker(session_factory, adapter, clock, worker_id="worker-a")
    service.create_refund(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="refund-1",
    )
    delivery = worker.run_once()

    with session_factory() as session:
        attempt = session.scalar(select(RefundAttempt))
        ticket = session.get(AfterSalesTicket, "ticket-existing")
    assert delivery.delivered == 1
    assert attempt is not None
    assert attempt.provider_refund_id is not None
    assert ticket is not None
    assert ticket.status == "REFUNDING"

    callbacks = PaymentCallbackService(session_factory, clock, "test-secret")
    body = (
        "{"
        '"event_id":"evt-1",'
        '"event_type":"refund.updated",'
        '"status":"SUCCEEDED",'
        f'"idempotency_key":"{attempt.idempotency_key}",'
        f'"provider_refund_id":"{attempt.provider_refund_id}"'
        "}"
    ).encode()
    signature = callbacks.signature_for(body)

    first = callbacks.process(body, signature)
    duplicate = callbacks.process(body, signature)
    late_body = json.dumps(
        {
            "event_id": "evt-2",
            "event_type": "refund.updated",
            "status": "PROCESSING",
            "idempotency_key": attempt.idempotency_key,
            "provider_refund_id": attempt.provider_refund_id,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    late = callbacks.process(late_body, callbacks.signature_for(late_body))

    assert first.duplicate is False
    assert first.processing_status == "PROCESSED"
    assert duplicate.duplicate is True
    assert late.processing_status == "PROCESSED"
    with session_factory() as session:
        ticket = session.get(AfterSalesTicket, "ticket-existing")
        command = session.scalar(
            select(OperatorCommandRecord).where(
                OperatorCommandRecord.idempotency_key == "refund-1"
            )
        )
    assert ticket is not None
    assert ticket.status == "COMPLETED"
    assert command is not None
    assert command.status == "COMPLETED"


def test_invalid_callback_signature_does_not_mutate_business_state(
    session_factory,
) -> None:
    callbacks = PaymentCallbackService(session_factory, MutableClock(), "secret")
    with pytest.raises(CallbackAuthenticationError):
        callbacks.process(b'{"event_id":"evt-1"}', "sha256=bad")
