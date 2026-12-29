import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.exc import StaleDataError

from app.core.clock import Clock
from app.domain.after_sales import (
    AfterSalesAction,
    AfterSalesActorType,
    AfterSalesStatus,
    InspectionResult,
    TransitionAudit,
)
from app.domain.operations import (
    OperatorCommandStatus,
    OperatorOperation,
    OperatorRole,
    RefundAttemptStatus,
)
from app.domain.reliability import OutboxEventType, OutboxStatus
from app.models import (
    AfterSalesEvent,
    AfterSalesNote,
    AfterSalesReview,
    AfterSalesTicket,
    InspectionRecord,
    Operator,
    OperatorCommandRecord,
    OrderItem,
    OutboxEvent,
    RefundAttempt,
    RefundRecord,
    ReturnShipment,
    Tenant,
)
from app.schemas.operations import (
    OperatorCommandResult,
    OperatorEventDetail,
    OperatorInspectionDetail,
    OperatorNoteDetail,
    OperatorRefundAttemptDetail,
    OperatorRefundDetail,
    OperatorReviewDetail,
    OperatorShipmentDetail,
    OperatorTicketDetail,
    OperatorTicketSummary,
)
from app.services.after_sales_workflow import (
    apply_after_sales_transition,
)
from app.services.exceptions import (
    AfterSalesConcurrentUpdateError,
    AfterSalesFactMissingError,
    AfterSalesNotFoundError,
    OperatorCommandInProgressError,
    OperatorIdempotencyConflictError,
    OperatorNotFoundError,
    OperatorPermissionDeniedError,
    RefundPreconditionError,
    TicketAssignmentRequiredError,
)
from app.services.notifications import (
    record_inspection_failed_notification,
    record_return_approved_notification,
    record_return_rejected_notification,
)
from app.services.return_tickets import _STATUS_LABELS, _parse_status


@dataclass(frozen=True, slots=True)
class _Outcome:
    entity_id: str | None
    message: str


class AfterSalesOperationsService:
    """Transactional operator commands for the after-sales workbench."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        clock: Clock,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock

    @staticmethod
    def _require_text(value: str, field: str, *, max_length: int = 2000) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError(f"{field} must not be blank")
        if len(normalized) > max_length:
            raise ValueError(f"{field} must not exceed {max_length} characters")
        return normalized

    @staticmethod
    def _load_operator(session: Session, operator_id: str) -> Operator:
        operator = session.get(Operator, operator_id)
        if operator is None:
            raise OperatorNotFoundError(operator_id)
        if not operator.is_active:
            raise OperatorPermissionDeniedError("Operator is inactive")
        tenant = session.get(Tenant, operator.tenant_id)
        if tenant is None or not tenant.is_active:
            raise OperatorPermissionDeniedError("Tenant is inactive")
        OperatorRole(operator.role)
        return operator

    @staticmethod
    def _load_ticket(
        session: Session,
        ticket_no: str,
        *,
        tenant_id: str | None = None,
    ) -> AfterSalesTicket:
        filters = [AfterSalesTicket.ticket_no == ticket_no]
        if tenant_id is not None:
            filters.append(AfterSalesTicket.tenant_id == tenant_id)
        ticket = session.scalar(
            select(AfterSalesTicket).where(*filters)
        )
        if ticket is None:
            raise AfterSalesNotFoundError(ticket_no)
        return ticket

    @staticmethod
    def _require_assignment(ticket: AfterSalesTicket, operator: Operator) -> None:
        if ticket.assigned_operator_id != operator.operator_id:
            raise TicketAssignmentRequiredError(
                "Ticket must be claimed by the acting operator"
            )

    @staticmethod
    def _fingerprint(
        operation: OperatorOperation,
        ticket_no: str,
        payload: Mapping[str, Any],
    ) -> str:
        serialized = json.dumps(
            {
                "operation": operation.value,
                "ticket_no": ticket_no,
                "payload": payload,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return sha256(serialized.encode("utf-8")).hexdigest()

    @staticmethod
    def _validate_idempotency_key(idempotency_key: str) -> str:
        normalized = idempotency_key.strip()
        if not normalized:
            raise ValueError("idempotency_key must not be blank")
        if len(normalized) > 128:
            raise ValueError("idempotency_key must not exceed 128 characters")
        return normalized

    @staticmethod
    def _replay_command(
        session: Session,
        *,
        operator_id: str,
        idempotency_key: str,
        fingerprint: str,
    ) -> OperatorCommandResult | None:
        record = session.scalar(
            select(OperatorCommandRecord).where(
                OperatorCommandRecord.operator_id == operator_id,
                OperatorCommandRecord.idempotency_key == idempotency_key,
            )
        )
        if record is None:
            return None
        if record.request_fingerprint != fingerprint:
            raise OperatorIdempotencyConflictError(idempotency_key)
        if record.status != OperatorCommandStatus.COMPLETED.value:
            raise OperatorCommandInProgressError(idempotency_key)
        if record.response_payload is None:
            raise RuntimeError("Completed operator command has no response")
        return OperatorCommandResult(**record.response_payload)

    def _replay_after_conflict(
        self,
        *,
        operator_id: str,
        idempotency_key: str,
        fingerprint: str,
    ) -> OperatorCommandResult | None:
        with self._session_factory() as session:
            return self._replay_command(
                session,
                operator_id=operator_id,
                idempotency_key=idempotency_key,
                fingerprint=fingerprint,
            )

    def _run_command(
        self,
        *,
        operator_id: str,
        ticket_no: str,
        operation: OperatorOperation,
        idempotency_key: str,
        payload: Mapping[str, Any],
        command: Callable[
            [Session, Operator, AfterSalesTicket],
            _Outcome,
        ],
    ) -> OperatorCommandResult:
        key = self._validate_idempotency_key(idempotency_key)
        fingerprint = self._fingerprint(operation, ticket_no, payload)
        try:
            with self._session_factory() as session:
                with session.begin():
                    operator = self._load_operator(session, operator_id)
                    ticket = self._load_ticket(
                        session,
                        ticket_no,
                        tenant_id=operator.tenant_id,
                    )
                    replay = self._replay_command(
                        session,
                        operator_id=operator_id,
                        idempotency_key=key,
                        fingerprint=fingerprint,
                    )
                    if replay is not None:
                        return replay

                    outcome = command(session, operator, ticket)
                    session.flush()
                    result = OperatorCommandResult(
                        operation=operation.value,
                        ticket_no=ticket.ticket_no,
                        status=ticket.status,
                        assigned_operator_id=ticket.assigned_operator_id,
                        ticket_version=ticket.version_id,
                        entity_id=outcome.entity_id,
                        message=outcome.message,
                    )
                    now = self._clock.now()
                    session.add(
                        OperatorCommandRecord(
                            command_id=str(uuid4()),
                            operator_id=operator_id,
                            ticket_id=ticket.ticket_id,
                            operation=operation.value,
                            idempotency_key=key,
                            request_fingerprint=fingerprint,
                            status=OperatorCommandStatus.COMPLETED.value,
                            response_payload=asdict(result),
                            created_at=now,
                            completed_at=now,
                        )
                    )
                    return result
        except IntegrityError as error:
            replay = self._replay_after_conflict(
                operator_id=operator_id,
                idempotency_key=key,
                fingerprint=fingerprint,
            )
            if replay is not None:
                return replay
            raise error
        except StaleDataError as error:
            replay = self._replay_after_conflict(
                operator_id=operator_id,
                idempotency_key=key,
                fingerprint=fingerprint,
            )
            if replay is not None:
                return replay
            raise AfterSalesConcurrentUpdateError(
                "Ticket changed while the command was executing"
            ) from error

    @staticmethod
    def _add_event(
        session: Session,
        ticket: AfterSalesTicket,
        *,
        event_type: str,
        actor: Operator,
        occurred_at: datetime,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        session.add(
            AfterSalesEvent(
                event_id=str(uuid4()),
                ticket_id=ticket.ticket_id,
                event_type=event_type,
                from_status=ticket.status,
                to_status=ticket.status,
                actor_type=AfterSalesActorType.OPERATOR.value,
                actor_id=actor.operator_id,
                details=dict(details or {}),
                occurred_at=occurred_at,
            )
        )

    @staticmethod
    def _audit(operator: Operator, details: Mapping[str, Any] | None = None) -> TransitionAudit:
        return TransitionAudit(
            actor_type=AfterSalesActorType.OPERATOR,
            actor_id=operator.operator_id,
            details=dict(details or {}),
        )

    def claim_ticket(
        self, *, operator_id: str, ticket_no: str, idempotency_key: str
    ) -> OperatorCommandResult:
        def command(
            session: Session, operator: Operator, ticket: AfterSalesTicket
        ) -> _Outcome:
            if ticket.assigned_operator_id == operator.operator_id:
                return _Outcome(operator.operator_id, "工单已由当前客服认领。")
            if ticket.assigned_operator_id is not None:
                raise OperatorPermissionDeniedError("Ticket is assigned to another operator")
            now = self._clock.now()
            ticket.assigned_operator_id = operator.operator_id
            ticket.assigned_at = now
            ticket.updated_at = now
            self._add_event(
                session,
                ticket,
                event_type=OperatorOperation.CLAIM_TICKET.value,
                actor=operator,
                occurred_at=now,
            )
            return _Outcome(operator.operator_id, "工单认领成功。")

        return self._run_command(
            operator_id=operator_id,
            ticket_no=ticket_no,
            operation=OperatorOperation.CLAIM_TICKET,
            idempotency_key=idempotency_key,
            payload={},
            command=command,
        )

    def release_ticket(
        self, *, operator_id: str, ticket_no: str, idempotency_key: str
    ) -> OperatorCommandResult:
        def command(
            session: Session, operator: Operator, ticket: AfterSalesTicket
        ) -> _Outcome:
            if ticket.assigned_operator_id is None:
                return _Outcome(None, "工单当前未被认领。")
            if (
                ticket.assigned_operator_id != operator.operator_id
                and operator.role != OperatorRole.SUPERVISOR.value
            ):
                raise OperatorPermissionDeniedError("Only the assignee or a supervisor may release")
            previous = ticket.assigned_operator_id
            now = self._clock.now()
            ticket.assigned_operator_id = None
            ticket.assigned_at = None
            ticket.updated_at = now
            self._add_event(
                session,
                ticket,
                event_type=OperatorOperation.RELEASE_TICKET.value,
                actor=operator,
                occurred_at=now,
                details={"previous_operator_id": previous},
            )
            return _Outcome(None, "工单已释放。")

        return self._run_command(
            operator_id=operator_id,
            ticket_no=ticket_no,
            operation=OperatorOperation.RELEASE_TICKET,
            idempotency_key=idempotency_key,
            payload={},
            command=command,
        )

    def approve_ticket(
        self,
        *,
        operator_id: str,
        ticket_no: str,
        notes: str,
        idempotency_key: str,
    ) -> OperatorCommandResult:
        normalized_notes = notes.strip()
        if len(normalized_notes) > 2000:
            raise ValueError("notes must not exceed 2000 characters")

        def command(
            session: Session, operator: Operator, ticket: AfterSalesTicket
        ) -> _Outcome:
            self._require_assignment(ticket, operator)
            now = self._clock.now()
            review = AfterSalesReview(
                review_id=str(uuid4()),
                ticket_id=ticket.ticket_id,
                decision="APPROVED",
                notes=normalized_notes,
                reviewer_id=operator.operator_id,
                reviewed_at=now,
            )
            session.add(review)
            apply_after_sales_transition(
                session,
                ticket,
                AfterSalesAction.APPROVE,
                occurred_at=now,
                audit=self._audit(operator, {"review_id": review.review_id}),
            )
            record_return_approved_notification(
                session,
                ticket=ticket,
                occurred_at=now,
            )
            return _Outcome(review.review_id, "退货申请审核通过。")

        return self._run_command(
            operator_id=operator_id,
            ticket_no=ticket_no,
            operation=OperatorOperation.APPROVE_TICKET,
            idempotency_key=idempotency_key,
            payload={"notes": normalized_notes},
            command=command,
        )

    def reject_ticket(
        self,
        *,
        operator_id: str,
        ticket_no: str,
        notes: str,
        idempotency_key: str,
    ) -> OperatorCommandResult:
        normalized_notes = self._require_text(notes, "notes")

        def command(
            session: Session, operator: Operator, ticket: AfterSalesTicket
        ) -> _Outcome:
            self._require_assignment(ticket, operator)
            now = self._clock.now()
            review = AfterSalesReview(
                review_id=str(uuid4()),
                ticket_id=ticket.ticket_id,
                decision="REJECTED",
                notes=normalized_notes,
                reviewer_id=operator.operator_id,
                reviewed_at=now,
            )
            session.add(review)
            apply_after_sales_transition(
                session,
                ticket,
                AfterSalesAction.REJECT,
                occurred_at=now,
                audit=self._audit(operator, {"review_id": review.review_id}),
            )
            record_return_rejected_notification(
                session,
                ticket=ticket,
                occurred_at=now,
            )
            return _Outcome(review.review_id, "退货申请已拒绝。")

        return self._run_command(
            operator_id=operator_id,
            ticket_no=ticket_no,
            operation=OperatorOperation.REJECT_TICKET,
            idempotency_key=idempotency_key,
            payload={"notes": normalized_notes},
            command=command,
        )

    def register_return_shipment(
        self,
        *,
        operator_id: str,
        ticket_no: str,
        carrier: str,
        tracking_no: str,
        idempotency_key: str,
    ) -> OperatorCommandResult:
        carrier = self._require_text(carrier, "carrier", max_length=100)
        tracking_no = self._require_text(tracking_no, "tracking_no", max_length=128)

        def command(
            session: Session, operator: Operator, ticket: AfterSalesTicket
        ) -> _Outcome:
            self._require_assignment(ticket, operator)
            now = self._clock.now()
            shipment = ReturnShipment(
                shipment_id=str(uuid4()),
                ticket_id=ticket.ticket_id,
                carrier=carrier,
                tracking_no=tracking_no,
                status="IN_TRANSIT",
                idempotency_key=f"shipment:{ticket.ticket_id}",
                shipped_at=now,
                created_at=now,
                updated_at=now,
            )
            session.add(shipment)
            apply_after_sales_transition(
                session,
                ticket,
                AfterSalesAction.REGISTER_SHIPMENT,
                occurred_at=now,
                audit=self._audit(operator, {"shipment_id": shipment.shipment_id}),
            )
            return _Outcome(shipment.shipment_id, "回寄物流已登记。")

        return self._run_command(
            operator_id=operator_id,
            ticket_no=ticket_no,
            operation=OperatorOperation.REGISTER_RETURN_SHIPMENT,
            idempotency_key=idempotency_key,
            payload={"carrier": carrier, "tracking_no": tracking_no},
            command=command,
        )

    def mark_shipment_received(
        self, *, operator_id: str, ticket_no: str, idempotency_key: str
    ) -> OperatorCommandResult:
        def command(
            session: Session, operator: Operator, ticket: AfterSalesTicket
        ) -> _Outcome:
            self._require_assignment(ticket, operator)
            shipment = session.scalar(
                select(ReturnShipment).where(
                    ReturnShipment.ticket_id == ticket.ticket_id
                )
            )
            if shipment is None:
                raise AfterSalesFactMissingError("Return shipment is missing")
            now = self._clock.now()
            shipment.status = "RECEIVED"
            shipment.received_at = now
            shipment.updated_at = now
            apply_after_sales_transition(
                session,
                ticket,
                AfterSalesAction.MARK_RECEIVED,
                occurred_at=now,
                audit=self._audit(operator, {"shipment_id": shipment.shipment_id}),
            )
            return _Outcome(shipment.shipment_id, "仓库已签收回寄包裹。")

        return self._run_command(
            operator_id=operator_id,
            ticket_no=ticket_no,
            operation=OperatorOperation.MARK_SHIPMENT_RECEIVED,
            idempotency_key=idempotency_key,
            payload={},
            command=command,
        )

    def begin_inspection(
        self, *, operator_id: str, ticket_no: str, idempotency_key: str
    ) -> OperatorCommandResult:
        def command(
            session: Session, operator: Operator, ticket: AfterSalesTicket
        ) -> _Outcome:
            self._require_assignment(ticket, operator)
            apply_after_sales_transition(
                session,
                ticket,
                AfterSalesAction.BEGIN_INSPECTION,
                occurred_at=self._clock.now(),
                audit=self._audit(operator),
            )
            return _Outcome(None, "仓库已开始质检。")

        return self._run_command(
            operator_id=operator_id,
            ticket_no=ticket_no,
            operation=OperatorOperation.BEGIN_INSPECTION,
            idempotency_key=idempotency_key,
            payload={},
            command=command,
        )

    def complete_inspection(
        self,
        *,
        operator_id: str,
        ticket_no: str,
        result: InspectionResult | str,
        notes: str,
        idempotency_key: str,
    ) -> OperatorCommandResult:
        inspection_result = InspectionResult(result)
        normalized_notes = notes.strip()
        if inspection_result is InspectionResult.FAILED:
            normalized_notes = self._require_text(normalized_notes, "notes")
        elif len(normalized_notes) > 2000:
            raise ValueError("notes must not exceed 2000 characters")

        def command(
            session: Session, operator: Operator, ticket: AfterSalesTicket
        ) -> _Outcome:
            self._require_assignment(ticket, operator)
            now = self._clock.now()
            inspection = InspectionRecord(
                inspection_id=str(uuid4()),
                ticket_id=ticket.ticket_id,
                result=inspection_result.value,
                notes=normalized_notes,
                inspector_id=operator.operator_id,
                inspected_at=now,
            )
            session.add(inspection)
            action = (
                AfterSalesAction.PASS_INSPECTION
                if inspection_result is InspectionResult.PASSED
                else AfterSalesAction.FAIL_INSPECTION
            )
            apply_after_sales_transition(
                session,
                ticket,
                action,
                occurred_at=now,
                audit=self._audit(
                    operator,
                    {"inspection_id": inspection.inspection_id},
                ),
            )
            if inspection_result is InspectionResult.FAILED:
                record_inspection_failed_notification(
                    session,
                    ticket=ticket,
                    occurred_at=now,
                )
            message = (
                "质检通过，工单进入退款阶段。"
                if inspection_result is InspectionResult.PASSED
                else "质检未通过，工单已结束。"
            )
            return _Outcome(inspection.inspection_id, message)

        return self._run_command(
            operator_id=operator_id,
            ticket_no=ticket_no,
            operation=OperatorOperation.COMPLETE_INSPECTION,
            idempotency_key=idempotency_key,
            payload={
                "result": inspection_result.value,
                "notes": normalized_notes,
            },
            command=command,
        )

    def add_internal_note(
        self,
        *,
        operator_id: str,
        ticket_no: str,
        content: str,
        idempotency_key: str,
    ) -> OperatorCommandResult:
        normalized_content = self._require_text(content, "content")

        def command(
            session: Session, operator: Operator, ticket: AfterSalesTicket
        ) -> _Outcome:
            self._require_assignment(ticket, operator)
            now = self._clock.now()
            note = AfterSalesNote(
                note_id=str(uuid4()),
                ticket_id=ticket.ticket_id,
                author_id=operator.operator_id,
                content=normalized_content,
                created_at=now,
            )
            session.add(note)
            ticket.updated_at = now
            self._add_event(
                session,
                ticket,
                event_type=OperatorOperation.ADD_INTERNAL_NOTE.value,
                actor=operator,
                occurred_at=now,
                details={"note_id": note.note_id},
            )
            return _Outcome(note.note_id, "内部备注已添加。")

        return self._run_command(
            operator_id=operator_id,
            ticket_no=ticket_no,
            operation=OperatorOperation.ADD_INTERNAL_NOTE,
            idempotency_key=idempotency_key,
            payload={"content": normalized_content},
            command=command,
        )

    def _external_refund_key(
        self,
        *,
        operator_id: str,
        operation: OperatorOperation,
        idempotency_key: str,
    ) -> str:
        payload = f"{operator_id}|{operation.value}|{idempotency_key}"
        return f"refund-{sha256(payload.encode('utf-8')).hexdigest()}"

    def _enqueue_refund_attempt(
        self,
        *,
        operator_id: str,
        ticket_no: str,
        operation: OperatorOperation,
        idempotency_key: str,
        retry: bool,
    ) -> OperatorCommandResult:
        key = self._validate_idempotency_key(idempotency_key)
        fingerprint = self._fingerprint(operation, ticket_no, {})
        external_key = self._external_refund_key(
            operator_id=operator_id,
            operation=operation,
            idempotency_key=key,
        )
        with self._session_factory() as session:
            with session.begin():
                operator = self._load_operator(session, operator_id)
                ticket = self._load_ticket(
                    session,
                    ticket_no,
                    tenant_id=operator.tenant_id,
                )
                command_record = session.scalar(
                    select(OperatorCommandRecord).where(
                        OperatorCommandRecord.operator_id == operator_id,
                        OperatorCommandRecord.idempotency_key == key,
                    )
                )
                if command_record is not None:
                    if command_record.request_fingerprint != fingerprint:
                        raise OperatorIdempotencyConflictError(key)
                    if command_record.response_payload is not None:
                        return OperatorCommandResult(**command_record.response_payload)
                    raise OperatorCommandInProgressError(key)
                self._require_assignment(ticket, operator)
                now = self._clock.now()
                refund = session.scalar(
                    select(RefundRecord).where(
                        RefundRecord.ticket_id == ticket.ticket_id
                    )
                )
                if retry:
                    if refund is None:
                        raise RefundPreconditionError("No refund exists to retry")
                    apply_after_sales_transition(
                        session,
                        ticket,
                        AfterSalesAction.RETRY_REFUND,
                        occurred_at=now,
                        audit=self._audit(operator),
                    )
                    refund.status = "PROCESSING"
                    refund.failure_code = None
                    refund.failure_message = None
                    refund.updated_at = now
                else:
                    if ticket.status != AfterSalesStatus.REFUNDING.value:
                        raise RefundPreconditionError(
                            "Refund can only be created while the ticket is REFUNDING"
                        )
                    if refund is not None:
                        raise RefundPreconditionError("Ticket already has a refund record")
                    inspection = session.scalar(
                        select(InspectionRecord).where(
                            InspectionRecord.ticket_id == ticket.ticket_id
                        )
                    )
                    if inspection is None or inspection.result != "PASSED":
                        raise RefundPreconditionError(
                            "A passed inspection is required before refund"
                        )
                    item = session.get(OrderItem, ticket.order_item_id)
                    if item is None:
                        raise RefundPreconditionError("Order item is missing")
                    amount_cents = item.unit_price_cents * ticket.quantity
                    refund = RefundRecord(
                        refund_id=str(uuid4()),
                        ticket_id=ticket.ticket_id,
                        amount_cents=amount_cents,
                        currency="CNY",
                        status="PROCESSING",
                        idempotency_key=f"refund:{ticket.ticket_id}",
                        created_at=now,
                        updated_at=now,
                    )
                    session.add(refund)
                    session.flush()
                    self._add_event(
                        session,
                        ticket,
                        event_type=OperatorOperation.CREATE_REFUND.value,
                        actor=operator,
                        occurred_at=now,
                        details={"refund_id": refund.refund_id},
                    )

                command_id = str(uuid4())
                attempt_count = session.scalar(
                    select(func.count())
                    .select_from(RefundAttempt)
                    .where(RefundAttempt.refund_id == refund.refund_id)
                )
                attempt_number = (attempt_count or 0) + 1
                attempt_id = str(uuid4())
                attempt = RefundAttempt(
                    attempt_id=attempt_id,
                    refund_id=refund.refund_id,
                    command_id=command_id,
                    attempt_number=attempt_number,
                    idempotency_key=external_key,
                    status=RefundAttemptStatus.PROCESSING.value,
                    created_at=now,
                    updated_at=now,
                )
                session.add(attempt)
                session.flush([ticket])
                accepted_result = OperatorCommandResult(
                    operation=operation.value,
                    ticket_no=ticket.ticket_no,
                    status=ticket.status,
                    assigned_operator_id=ticket.assigned_operator_id,
                    ticket_version=ticket.version_id,
                    entity_id=refund.refund_id,
                    message="退款请求已进入可靠处理队列。",
                )
                session.add(
                    OperatorCommandRecord(
                        command_id=command_id,
                        operator_id=operator_id,
                        ticket_id=ticket.ticket_id,
                        operation=operation.value,
                        idempotency_key=key,
                        request_fingerprint=fingerprint,
                        status=OperatorCommandStatus.STARTED.value,
                        response_payload=asdict(accepted_result),
                        created_at=now,
                    )
                )
                session.add(
                    OutboxEvent(
                        event_id=str(uuid4()),
                        tenant_id=ticket.tenant_id,
                        aggregate_type="REFUND_ATTEMPT",
                        aggregate_id=attempt_id,
                        event_type=OutboxEventType.REFUND_REQUESTED.value,
                        payload={
                            "ticket_id": ticket.ticket_id,
                            "order_id": ticket.order_id,
                            "refund_id": refund.refund_id,
                            "attempt_id": attempt_id,
                            "command_id": command_id,
                            "operator_id": operator_id,
                            "idempotency_key": external_key,
                            "amount_cents": refund.amount_cents,
                            "currency": refund.currency,
                        },
                        status=OutboxStatus.PENDING.value,
                        attempt_count=0,
                        max_attempts=5,
                        available_at=now,
                        version_id=1,
                        created_at=now,
                        updated_at=now,
                    )
                )
                return accepted_result

    def create_refund(
        self, *, operator_id: str, ticket_no: str, idempotency_key: str
    ) -> OperatorCommandResult:
        return self._enqueue_refund_attempt(
            operator_id=operator_id,
            ticket_no=ticket_no,
            idempotency_key=idempotency_key,
            operation=OperatorOperation.CREATE_REFUND,
            retry=False,
        )

    def retry_refund(
        self, *, operator_id: str, ticket_no: str, idempotency_key: str
    ) -> OperatorCommandResult:
        return self._enqueue_refund_attempt(
            operator_id=operator_id,
            ticket_no=ticket_no,
            idempotency_key=idempotency_key,
            operation=OperatorOperation.RETRY_REFUND,
            retry=True,
        )

    def list_tickets(
        self,
        *,
        operator_id: str,
        status: AfterSalesStatus | None = None,
        assigned_to_me: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[OperatorTicketSummary]:
        if limit < 1 or limit > 100:
            raise ValueError("limit must be between 1 and 100")
        if offset < 0:
            raise ValueError("offset must not be negative")
        with self._session_factory() as session:
            operator = self._load_operator(session, operator_id)
            statement = (
                select(AfterSalesTicket, OrderItem, Operator)
                .join(OrderItem, OrderItem.order_item_id == AfterSalesTicket.order_item_id)
                .outerjoin(
                    Operator,
                    Operator.operator_id == AfterSalesTicket.assigned_operator_id,
                )
                .where(AfterSalesTicket.tenant_id == operator.tenant_id)
                .order_by(
                    AfterSalesTicket.created_at.desc(),
                    AfterSalesTicket.ticket_id.desc(),
                )
                .limit(limit)
                .offset(offset)
            )
            if status is not None:
                statement = statement.where(AfterSalesTicket.status == status.value)
            if assigned_to_me:
                statement = statement.where(
                    AfterSalesTicket.assigned_operator_id == operator_id
                )
            rows = session.execute(statement).all()
            return [
                OperatorTicketSummary(
                    ticket_no=ticket.ticket_no,
                    order_id=ticket.order_id,
                    customer_id=ticket.user_id,
                    product_name=item.product_name_snapshot,
                    quantity=ticket.quantity,
                    status=ticket.status,
                    status_label=_STATUS_LABELS[_parse_status(ticket.status)],
                    assigned_operator_id=ticket.assigned_operator_id,
                    assigned_operator_name=(
                        assigned.display_name if assigned is not None else None
                    ),
                    version_id=ticket.version_id,
                    created_at=ticket.created_at,
                    updated_at=ticket.updated_at,
                )
                for ticket, item, assigned in rows
            ]

    def get_ticket(
        self, *, operator_id: str, ticket_no: str
    ) -> OperatorTicketDetail:
        with self._session_factory() as session:
            operator = self._load_operator(session, operator_id)
            row = session.execute(
                select(AfterSalesTicket, OrderItem, Operator)
                .join(OrderItem, OrderItem.order_item_id == AfterSalesTicket.order_item_id)
                .outerjoin(
                    Operator,
                    Operator.operator_id == AfterSalesTicket.assigned_operator_id,
                )
                .where(
                    AfterSalesTicket.ticket_no == ticket_no,
                    AfterSalesTicket.tenant_id == operator.tenant_id,
                )
            ).one_or_none()
            if row is None:
                raise AfterSalesNotFoundError(ticket_no)
            ticket, item, assigned = row

            review = session.scalar(
                select(AfterSalesReview).where(
                    AfterSalesReview.ticket_id == ticket.ticket_id
                )
            )
            shipment = session.scalar(
                select(ReturnShipment).where(
                    ReturnShipment.ticket_id == ticket.ticket_id
                )
            )
            inspection = session.scalar(
                select(InspectionRecord).where(
                    InspectionRecord.ticket_id == ticket.ticket_id
                )
            )
            refund = session.scalar(
                select(RefundRecord).where(
                    RefundRecord.ticket_id == ticket.ticket_id
                )
            )
            events = list(
                session.scalars(
                    select(AfterSalesEvent)
                    .where(AfterSalesEvent.ticket_id == ticket.ticket_id)
                    .order_by(AfterSalesEvent.occurred_at.asc())
                )
            )
            notes = list(
                session.scalars(
                    select(AfterSalesNote)
                    .where(AfterSalesNote.ticket_id == ticket.ticket_id)
                    .order_by(AfterSalesNote.created_at.asc())
                )
            )
            attempts = (
                list(
                    session.scalars(
                        select(RefundAttempt)
                        .where(RefundAttempt.refund_id == refund.refund_id)
                        .order_by(RefundAttempt.attempt_number.asc())
                    )
                )
                if refund is not None
                else []
            )
            return OperatorTicketDetail(
                ticket_no=ticket.ticket_no,
                order_id=ticket.order_id,
                customer_id=ticket.user_id,
                product_name=item.product_name_snapshot,
                quantity=ticket.quantity,
                status=ticket.status,
                status_label=_STATUS_LABELS[_parse_status(ticket.status)],
                assigned_operator_id=ticket.assigned_operator_id,
                assigned_operator_name=(
                    assigned.display_name if assigned is not None else None
                ),
                version_id=ticket.version_id,
                created_at=ticket.created_at,
                updated_at=ticket.updated_at,
                reason=ticket.reason,
                order_item_id=ticket.order_item_id,
                unit_price_cents=item.unit_price_cents,
                review=(
                    OperatorReviewDetail(
                        decision=review.decision,
                        notes=review.notes,
                        reviewer_id=review.reviewer_id,
                        reviewed_at=review.reviewed_at,
                    )
                    if review is not None
                    else None
                ),
                shipment=(
                    OperatorShipmentDetail(
                        shipment_id=shipment.shipment_id,
                        carrier=shipment.carrier,
                        tracking_no=shipment.tracking_no,
                        status=shipment.status,
                        shipped_at=shipment.shipped_at,
                        received_at=shipment.received_at,
                    )
                    if shipment is not None
                    else None
                ),
                inspection=(
                    OperatorInspectionDetail(
                        inspection_id=inspection.inspection_id,
                        result=inspection.result,
                        notes=inspection.notes,
                        inspector_id=inspection.inspector_id,
                        inspected_at=inspection.inspected_at,
                    )
                    if inspection is not None
                    else None
                ),
                refund=(
                    OperatorRefundDetail(
                        refund_id=refund.refund_id,
                        amount_cents=refund.amount_cents,
                        currency=refund.currency,
                        status=refund.status,
                        failure_code=refund.failure_code,
                        failure_message=refund.failure_message,
                        attempts=tuple(
                            OperatorRefundAttemptDetail(
                                attempt_id=attempt.attempt_id,
                                attempt_number=attempt.attempt_number,
                                status=attempt.status,
                                provider_refund_id=attempt.provider_refund_id,
                                failure_code=attempt.failure_code,
                                failure_message=attempt.failure_message,
                                idempotency_key=attempt.idempotency_key,
                                created_at=attempt.created_at,
                                completed_at=attempt.completed_at,
                            )
                            for attempt in attempts
                        ),
                        completed_at=refund.completed_at,
                    )
                    if refund is not None
                    else None
                ),
                events=tuple(
                    OperatorEventDetail(
                        event_type=event.event_type,
                        from_status=event.from_status,
                        to_status=event.to_status,
                        actor_type=event.actor_type,
                        actor_id=event.actor_id,
                        details=dict(event.details),
                        occurred_at=event.occurred_at,
                    )
                    for event in events
                ),
                notes=tuple(
                    OperatorNoteDetail(
                        note_id=note.note_id,
                        author_id=note.author_id,
                        content=note.content,
                        created_at=note.created_at,
                    )
                    for note in notes
                ),
            )
