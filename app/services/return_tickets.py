from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.agent.policies import POLICY_VERSION
from app.domain.after_sales import (
    AfterSalesAction,
    AfterSalesActorType,
    AfterSalesStatus,
    TransitionAudit,
    allowed_actions,
)
from app.models import (
    AfterSalesEvent,
    AfterSalesTicket,
    OrderItem,
    RefundRecord,
    ReturnShipment,
    User,
)
from app.schemas.commerce import (
    AfterSalesTicketResult,
    ReturnRefundDetail,
    ReturnShipmentDetail,
    ReturnTicketDetail,
    ReturnTicketSummary,
    ReturnTimelineEntry,
)
from app.services.after_sales_workflow import (
    apply_after_sales_transition,
    record_return_submission,
)
from app.services.exceptions import (
    AfterSalesConcurrentUpdateError,
    AfterSalesNotFoundError,
    AfterSalesRejectedError,
    IdempotencyConflictError,
    OrderNotFoundError,
    ReturnCannotBeCancelledError,
)
from app.services.returns import ReturnEligibilityService

_STATUS_LABELS = {
    AfterSalesStatus.PENDING_REVIEW: "待审核",
    AfterSalesStatus.APPROVED_AWAITING_SHIPMENT: "审核通过，待寄回",
    AfterSalesStatus.IN_TRANSIT: "退货运输中",
    AfterSalesStatus.RECEIVED: "仓库已签收",
    AfterSalesStatus.INSPECTING: "质检中",
    AfterSalesStatus.REFUNDING: "退款处理中",
    AfterSalesStatus.REFUND_FAILED: "退款异常",
    AfterSalesStatus.COMPLETED: "退款完成",
    AfterSalesStatus.REJECTED: "审核未通过",
    AfterSalesStatus.INSPECTION_FAILED: "质检未通过",
    AfterSalesStatus.CANCELLED: "已撤销",
}

_NEXT_ACTIONS = {
    AfterSalesStatus.PENDING_REVIEW: "等待售后审核，审核完成前可以撤销申请。",
    AfterSalesStatus.APPROVED_AWAITING_SHIPMENT: "请寄回商品并保留物流信息。",
    AfterSalesStatus.IN_TRANSIT: "等待仓库签收退回的包裹。",
    AfterSalesStatus.RECEIVED: "仓库已签收，等待开始质检。",
    AfterSalesStatus.INSPECTING: "等待仓库完成质检。",
    AfterSalesStatus.REFUNDING: "退款正在处理，请耐心等待。",
    AfterSalesStatus.REFUND_FAILED: "退款处理异常，已等待人工处理，无需重复申请。",
    AfterSalesStatus.COMPLETED: "退款已完成，流程已结束。",
    AfterSalesStatus.REJECTED: "退货申请未通过审核，流程已结束。",
    AfterSalesStatus.INSPECTION_FAILED: "退回商品未通过质检，流程已结束。",
    AfterSalesStatus.CANCELLED: "退货申请已撤销，流程已结束。",
}

_EVENT_LABELS = {
    AfterSalesAction.SUBMIT_RETURN.value: "已提交退货申请",
    AfterSalesAction.APPROVE.value: "退货申请审核通过",
    AfterSalesAction.REJECT.value: "退货申请未通过审核",
    AfterSalesAction.CANCEL.value: "已撤销退货申请",
    AfterSalesAction.REGISTER_SHIPMENT.value: "已登记回寄物流",
    AfterSalesAction.MARK_RECEIVED.value: "仓库已签收退回商品",
    AfterSalesAction.BEGIN_INSPECTION.value: "仓库开始质检",
    AfterSalesAction.PASS_INSPECTION.value: "质检通过，进入退款阶段",
    AfterSalesAction.FAIL_INSPECTION.value: "退回商品未通过质检",
    AfterSalesAction.REFUND_SUCCEEDED.value: "退款已完成",
    AfterSalesAction.REFUND_FAILED.value: "退款处理失败",
    AfterSalesAction.RETRY_REFUND.value: "正在重试退款",
}


def _parse_status(value: str) -> AfterSalesStatus:
    try:
        return AfterSalesStatus(value)
    except ValueError as error:
        raise ValueError(f"Unknown after-sales status stored in database: {value}") from error


class ReturnTicketService(ReturnEligibilityService):
    @staticmethod
    def _to_result(ticket: AfterSalesTicket) -> AfterSalesTicketResult:
        return AfterSalesTicketResult(
            ticket_id=ticket.ticket_id,
            ticket_no=ticket.ticket_no,
            order_id=ticket.order_id,
            order_item_id=ticket.order_item_id,
            quantity=ticket.quantity,
            status=ticket.status,
            created_at=ticket.created_at,
        )

    def _match_existing(
        self, ticket: AfterSalesTicket, request_fingerprint: str
    ) -> AfterSalesTicketResult:
        if ticket.request_fingerprint != request_fingerprint:
            raise IdempotencyConflictError(
                "The idempotency key has already been used with different parameters"
            )
        return self._to_result(ticket)

    def create_return_ticket(
        self,
        *,
        user_id: str,
        order_id: str,
        order_item_id: str,
        quantity: int,
        reason: str,
        idempotency_key: str,
        request_fingerprint: str,
    ) -> AfterSalesTicketResult:
        if not reason.strip():
            raise ValueError("Return reason must not be blank")
        if not idempotency_key.strip():
            raise ValueError("Idempotency key must not be blank")
        if len(request_fingerprint) != 64:
            raise ValueError("Request fingerprint must be a SHA-256 hexadecimal digest")

        with self._session_factory() as session:
            try:
                with session.begin():
                    existing = session.scalar(
                        select(AfterSalesTicket).where(
                            AfterSalesTicket.idempotency_key == idempotency_key
                        )
                    )
                    if existing is not None:
                        return self._match_existing(existing, request_fingerprint)

                    eligibility = self._check_eligibility(
                        session,
                        user_id=user_id,
                        order_id=order_id,
                        order_item_id=order_item_id,
                        quantity=quantity,
                    )
                    if not eligibility.eligible:
                        raise AfterSalesRejectedError(eligibility)

                    now = self._clock.now()
                    user = session.get(User, user_id)
                    if user is None:
                        raise OrderNotFoundError("User was not found for the requested return")
                    ticket = AfterSalesTicket(
                        ticket_id=str(uuid4()),
                        ticket_no=f"R{now:%Y%m%d%H%M%S}{uuid4().hex[:8].upper()}",
                        user_id=user_id,
                        tenant_id=user.tenant_id,
                        order_id=order_id,
                        order_item_id=order_item_id,
                        ticket_type="RETURN",
                        reason=reason.strip(),
                        quantity=quantity,
                        status="PENDING_REVIEW",
                        idempotency_key=idempotency_key,
                        request_fingerprint=request_fingerprint,
                        created_at=now,
                        updated_at=now,
                        policy_version=POLICY_VERSION,
                    )
                    session.add(ticket)
                    session.flush()
                    record_return_submission(
                        session,
                        ticket,
                        occurred_at=now,
                        actor_type=AfterSalesActorType.USER,
                        actor_id=user_id,
                        details={"quantity": quantity},
                    )
                    return self._to_result(ticket)
            except IntegrityError:
                session.rollback()
                existing = session.scalar(
                    select(AfterSalesTicket).where(
                        AfterSalesTicket.idempotency_key == idempotency_key
                    )
                )
                if existing is not None:
                    return self._match_existing(existing, request_fingerprint)
                raise

    @staticmethod
    def _summarize(
        ticket: AfterSalesTicket, item: OrderItem
    ) -> ReturnTicketSummary:
        status = _parse_status(ticket.status)
        return ReturnTicketSummary(
            ticket_no=ticket.ticket_no,
            order_id=ticket.order_id,
            product_name=item.product_name_snapshot,
            quantity=ticket.quantity,
            status=status.value,
            status_label=_STATUS_LABELS[status],
            next_action=_NEXT_ACTIONS[status],
            can_cancel=AfterSalesAction.CANCEL in allowed_actions(status),
            created_at=ticket.created_at,
            updated_at=ticket.updated_at,
        )

    def list_return_tickets(self, *, user_id: str) -> list[ReturnTicketSummary]:
        """Return only tickets owned by the caller, newest first."""
        with self._session_factory() as session:
            rows = session.execute(
                select(AfterSalesTicket, OrderItem)
                .join(OrderItem, OrderItem.order_item_id == AfterSalesTicket.order_item_id)
                .where(AfterSalesTicket.user_id == user_id)
                .order_by(AfterSalesTicket.created_at.desc())
            ).all()
            return [self._summarize(ticket, item) for ticket, item in rows]

    def get_return_ticket(self, *, user_id: str, ticket_no: str) -> ReturnTicketDetail:
        """Return one user-visible ticket without exposing internal notes or IDs."""
        with self._session_factory() as session:
            row = session.execute(
                select(AfterSalesTicket, OrderItem)
                .join(OrderItem, OrderItem.order_item_id == AfterSalesTicket.order_item_id)
                .where(
                    AfterSalesTicket.user_id == user_id,
                    AfterSalesTicket.ticket_no == ticket_no,
                )
            ).one_or_none()
            if row is None:
                raise AfterSalesNotFoundError("Return ticket was not found for the current user")
            ticket, item = row
            summary = self._summarize(ticket, item)

            shipment = session.scalar(
                select(ReturnShipment).where(
                    ReturnShipment.ticket_id == ticket.ticket_id
                )
            )
            refund = session.scalar(
                select(RefundRecord).where(RefundRecord.ticket_id == ticket.ticket_id)
            )
            events = list(
                session.scalars(
                    select(AfterSalesEvent)
                    .where(
                        AfterSalesEvent.ticket_id == ticket.ticket_id,
                        AfterSalesEvent.event_type.in_(tuple(_EVENT_LABELS)),
                    )
                    .order_by(AfterSalesEvent.occurred_at.asc())
                )
            )
            timeline = tuple(
                ReturnTimelineEntry(
                    status=event.to_status,
                    label=_EVENT_LABELS.get(event.event_type, "退货状态已更新"),
                    occurred_at=event.occurred_at,
                )
                for event in events
            )
            shipment_detail = (
                ReturnShipmentDetail(
                    carrier=shipment.carrier,
                    tracking_no=shipment.tracking_no,
                    status=shipment.status,
                    shipped_at=shipment.shipped_at,
                    received_at=shipment.received_at,
                )
                if shipment is not None
                else None
            )
            refund_detail = (
                ReturnRefundDetail(
                    amount_cents=refund.amount_cents,
                    currency=refund.currency,
                    status=refund.status,
                    failure_reason=(
                        refund.failure_message or refund.failure_code
                        if refund.status == "FAILED"
                        else None
                    ),
                    completed_at=refund.completed_at,
                )
                if refund is not None
                else None
            )
            return ReturnTicketDetail(
                ticket_no=summary.ticket_no,
                order_id=summary.order_id,
                product_name=summary.product_name,
                quantity=summary.quantity,
                status=summary.status,
                status_label=summary.status_label,
                next_action=summary.next_action,
                can_cancel=summary.can_cancel,
                created_at=summary.created_at,
                updated_at=summary.updated_at,
                shipment=shipment_detail,
                refund=refund_detail,
                timeline=timeline,
            )

    def cancel_return_ticket(self, *, user_id: str, ticket_no: str) -> ReturnTicketDetail:
        """Cancel an owned ticket before shipment using an audited transition."""
        try:
            with self._session_factory() as session:
                with session.begin():
                    ticket = session.scalar(
                        select(AfterSalesTicket).where(
                            AfterSalesTicket.user_id == user_id,
                            AfterSalesTicket.ticket_no == ticket_no,
                        )
                    )
                    if ticket is None:
                        raise AfterSalesNotFoundError(
                            "Return ticket was not found for the current user"
                        )
                    current = _parse_status(ticket.status)
                    if current is not AfterSalesStatus.CANCELLED:
                        if AfterSalesAction.CANCEL not in allowed_actions(current):
                            raise ReturnCannotBeCancelledError(current.value)
                        apply_after_sales_transition(
                            session,
                            ticket,
                            AfterSalesAction.CANCEL,
                            occurred_at=self._clock.now(),
                            audit=TransitionAudit(
                                actor_type=AfterSalesActorType.USER,
                                actor_id=user_id,
                                details={},
                            ),
                        )
        except StaleDataError as error:
            current = self.get_return_ticket(user_id=user_id, ticket_no=ticket_no)
            if current.status == AfterSalesStatus.CANCELLED.value:
                return current
            if current.can_cancel:
                raise AfterSalesConcurrentUpdateError(
                    "Return ticket changed while the cancellation was being applied"
                ) from error
            raise ReturnCannotBeCancelledError(current.status) from error

        return self.get_return_ticket(user_id=user_id, ticket_no=ticket_no)
