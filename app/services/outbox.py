from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.domain.reliability import OutboxEventType, OutboxStatus
from app.integrations.contracts import PaymentPort, RefundCommand, RefundReceipt
from app.models import (
    AfterSalesTicket,
    OperatorCommandRecord,
    OutboxEvent,
    RefundAttempt,
    RefundRecord,
)
from app.services.refund_results import apply_refund_receipt


@dataclass(frozen=True, slots=True)
class OutboxRunSummary:
    attempted: int = 0
    delivered: int = 0
    retried: int = 0
    dead_lettered: int = 0
    lost_lease: int = 0


class OutboxWorker:
    """Lease-based worker that dispatches refund commands from durable outbox rows."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        payment_adapter: PaymentPort,
        clock: Clock,
        *,
        worker_id: str | None = None,
        lease_seconds: int = 60,
        retry_base_seconds: int = 2,
        retry_max_seconds: int = 300,
    ) -> None:
        self._session_factory = session_factory
        self._payment_adapter = payment_adapter
        self._clock = clock
        self._worker_id = worker_id or f"outbox-{uuid4().hex[:12]}"
        self._lease_seconds = lease_seconds
        self._retry_base_seconds = retry_base_seconds
        self._retry_max_seconds = retry_max_seconds

    def _claim(self, *, limit: int) -> list[dict]:
        now = self._clock.now()
        claimed: list[dict] = []
        with self._session_factory() as session:
            with session.begin():
                candidates = list(
                    session.scalars(
                        select(OutboxEvent)
                        .where(
                            (
                                (OutboxEvent.status == OutboxStatus.PENDING.value)
                                & (OutboxEvent.available_at <= now)
                            )
                            | (
                                (OutboxEvent.status == OutboxStatus.PROCESSING.value)
                                & (OutboxEvent.lease_expires_at <= now)
                            )
                        )
                        .order_by(OutboxEvent.available_at.asc())
                        .limit(limit)
                    )
                )
                for event in candidates:
                    claim = session.execute(
                        update(OutboxEvent)
                        .where(
                            OutboxEvent.event_id == event.event_id,
                            OutboxEvent.status == event.status,
                            OutboxEvent.version_id == event.version_id,
                        )
                        .values(
                            status=OutboxStatus.PROCESSING.value,
                            lease_owner=self._worker_id,
                            lease_expires_at=now
                            + timedelta(seconds=self._lease_seconds),
                            version_id=event.version_id + 1,
                            updated_at=now,
                        )
                    )
                    if claim.rowcount == 1:
                        claimed.append(
                            {
                                "event_id": event.event_id,
                                "event_type": event.event_type,
                                "payload": dict(event.payload),
                            }
                        )
        return claimed

    def _provider_receipt(
        self, event_type: str, payload: dict
    ) -> RefundReceipt:
        if event_type != OutboxEventType.REFUND_REQUESTED.value:
            raise ValueError(f"Unsupported outbox event type: {event_type}")
        command = RefundCommand(
            ticket_id=payload["ticket_id"],
            order_id=payload["order_id"],
            refund_id=payload["refund_id"],
            amount_cents=payload["amount_cents"],
            currency=payload["currency"],
            idempotency_key=payload["idempotency_key"],
        )
        with self._session_factory() as session:
            attempt = session.get(RefundAttempt, payload["attempt_id"])
            provider_refund_id = (
                attempt.provider_refund_id if attempt is not None else None
            )
        if provider_refund_id is not None:
            return self._payment_adapter.get_refund(
                provider_refund_id=provider_refund_id
            )
        return self._payment_adapter.create_refund(command)

    def _complete_delivery(self, event_id: str, receipt: RefundReceipt) -> bool:
        now = self._clock.now()
        with self._session_factory() as session:
            with session.begin():
                event = session.get(OutboxEvent, event_id)
                if event is None or event.lease_owner != self._worker_id:
                    return False
                payload = event.payload
                attempt = session.get(RefundAttempt, payload["attempt_id"])
                refund = session.get(RefundRecord, payload["refund_id"])
                command = session.get(OperatorCommandRecord, payload["command_id"])
                ticket = session.get(AfterSalesTicket, payload["ticket_id"])
                if None in (attempt, refund, command, ticket):
                    raise RuntimeError("Outbox refund references incomplete state")
                assert attempt is not None
                assert refund is not None
                assert command is not None
                assert ticket is not None
                apply_refund_receipt(
                    session,
                    attempt=attempt,
                    refund=refund,
                    ticket=ticket,
                    command=command,
                    receipt=receipt,
                    occurred_at=now,
                )
                event.status = OutboxStatus.SUCCEEDED.value
                event.last_error = None
                event.lease_owner = None
                event.lease_expires_at = None
                event.processed_at = now
                event.updated_at = now
                event.version_id += 1
        return True

    def _record_failure(self, event_id: str, error: Exception) -> str:
        now = self._clock.now()
        with self._session_factory() as session:
            with session.begin():
                event = session.get(OutboxEvent, event_id)
                if event is None or event.lease_owner != self._worker_id:
                    return "lost_lease"
                next_attempt = event.attempt_count + 1
                event.attempt_count = next_attempt
                event.last_error = f"{type(error).__name__}: {error}"[:2000]
                event.lease_owner = None
                event.lease_expires_at = None
                event.updated_at = now
                event.version_id += 1
                if next_attempt >= event.max_attempts:
                    event.status = OutboxStatus.DEAD_LETTER.value
                    event.processed_at = now
                    return "dead_lettered"
                delay = min(
                    self._retry_max_seconds,
                    self._retry_base_seconds * (2 ** (next_attempt - 1)),
                )
                event.status = OutboxStatus.PENDING.value
                event.available_at = now + timedelta(seconds=delay)
                return "retried"

    def run_once(self, *, limit: int = 20) -> OutboxRunSummary:
        claimed = self._claim(limit=limit)
        delivered = retried = dead_lettered = lost_lease = 0
        for event in claimed:
            try:
                receipt = self._provider_receipt(
                    event["event_type"],
                    event["payload"],
                )
                if self._complete_delivery(event["event_id"], receipt):
                    delivered += 1
                else:
                    lost_lease += 1
            except Exception as error:
                outcome = self._record_failure(event["event_id"], error)
                if outcome == "retried":
                    retried += 1
                elif outcome == "dead_lettered":
                    dead_lettered += 1
                else:
                    lost_lease += 1
        return OutboxRunSummary(
            attempted=len(claimed),
            delivered=delivered,
            retried=retried,
            dead_lettered=dead_lettered,
            lost_lease=lost_lease,
        )
