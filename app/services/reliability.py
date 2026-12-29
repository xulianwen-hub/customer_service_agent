from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.domain.operations import OperatorRole
from app.domain.reliability import OutboxStatus
from app.models import Operator, OutboxEvent
from app.schemas.reliability import OutboxEventDetail
from app.services.exceptions import (
    AfterSalesNotFoundError,
    OperatorPermissionDeniedError,
    OutboxStateConflictError,
)


class OutboxRecoveryService:
    """Inspect and manually requeue dead-lettered external side effects."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        clock: Clock,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock

    @staticmethod
    def _detail(event: OutboxEvent) -> OutboxEventDetail:
        return OutboxEventDetail(
            event_id=event.event_id,
            aggregate_type=event.aggregate_type,
            aggregate_id=event.aggregate_id,
            event_type=event.event_type,
            payload=dict(event.payload),
            status=event.status,
            attempt_count=event.attempt_count,
            max_attempts=event.max_attempts,
            available_at=event.available_at,
            lease_owner=event.lease_owner,
            lease_expires_at=event.lease_expires_at,
            last_error=event.last_error,
            requeue_count=event.requeue_count,
            last_requeued_by=event.last_requeued_by,
            created_at=event.created_at,
            updated_at=event.updated_at,
            processed_at=event.processed_at,
        )

    def list_events(
        self,
        *,
        operator_id: str,
        status: OutboxStatus | None = None,
        limit: int = 100,
    ) -> list[OutboxEventDetail]:
        if limit < 1 or limit > 200:
            raise ValueError("limit must be between 1 and 200")
        with self._session_factory() as session:
            operator = session.get(Operator, operator_id)
            if operator is None or not operator.is_active:
                raise OperatorPermissionDeniedError("Active operator is required")
            statement = select(OutboxEvent).order_by(
                OutboxEvent.created_at.desc(),
                OutboxEvent.event_id.desc(),
            ).where(OutboxEvent.tenant_id == operator.tenant_id)
            if status is not None:
                statement = statement.where(OutboxEvent.status == status.value)
            events = list(session.scalars(statement.limit(limit)))
            return [self._detail(event) for event in events]

    def requeue_dead_letter(
        self,
        *,
        operator_id: str,
        event_id: str,
    ) -> OutboxEventDetail:
        with self._session_factory() as session:
            with session.begin():
                operator = session.get(Operator, operator_id)
                if operator is None or not operator.is_active:
                    raise OperatorPermissionDeniedError("Active operator is required")
                if operator.role != OperatorRole.SUPERVISOR.value:
                    raise OperatorPermissionDeniedError(
                        "Only a supervisor may requeue dead letters"
                    )
                event = session.get(OutboxEvent, event_id)
                if event is None or event.tenant_id != operator.tenant_id:
                    raise AfterSalesNotFoundError(event_id)
                if event.status != OutboxStatus.DEAD_LETTER.value:
                    raise OutboxStateConflictError(
                        "Only DEAD_LETTER outbox events may be requeued"
                    )
                now = self._clock.now()
                event.status = OutboxStatus.PENDING.value
                event.attempt_count = 0
                event.available_at = now
                event.lease_owner = None
                event.lease_expires_at = None
                event.processed_at = None
                event.requeue_count += 1
                event.last_requeued_by = operator_id
                event.updated_at = now
                event.version_id += 1
                return self._detail(event)
