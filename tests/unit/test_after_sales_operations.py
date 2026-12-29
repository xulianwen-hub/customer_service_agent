
import pytest
from sqlalchemy import func, select

from app.domain.after_sales import InspectionResult
from app.domain.operations import OperatorRole
from app.integrations.contracts import (
    ExternalRefundStatus,
    IntegrationRecordNotFoundError,
    RefundCommand,
    RefundReceipt,
)
from app.integrations.local_adapters import LocalPaymentAdapter
from app.models import (
    AfterSalesReview,
    AfterSalesTicket,
    InspectionRecord,
    Operator,
    OperatorCommandRecord,
    RefundAttempt,
    RefundRecord,
    ReturnShipment,
    Tenant,
    User,
    UserNotification,
)
from app.services.exceptions import (
    AfterSalesNotFoundError,
    OperatorIdempotencyConflictError,
    OperatorPermissionDeniedError,
    TicketAssignmentRequiredError,
)
from app.services.operations import AfterSalesOperationsService
from app.services.outbox import OutboxWorker
from tests.unit.factories import add_active_ticket, add_order

pytestmark = pytest.mark.usefixtures("seed_base")


class SequencePaymentAdapter:
    def __init__(self, statuses: list[ExternalRefundStatus]) -> None:
        self._statuses = list(statuses)
        self.commands: list[RefundCommand] = []
        self.receipts: dict[str, RefundReceipt] = {}

    def create_refund(self, command: RefundCommand) -> RefundReceipt:
        existing = self.receipts.get(command.idempotency_key)
        if existing is not None:
            return existing
        status = self._statuses.pop(0)
        receipt = RefundReceipt(
            provider_refund_id=(
                f"provider-{len(self.commands) + 1}"
                if status is not ExternalRefundStatus.FAILED
                else None
            ),
            status=status,
            failure_code=(
                "CHANNEL_REJECTED"
                if status is ExternalRefundStatus.FAILED
                else None
            ),
            failure_message=(
                "支付渠道拒绝退款"
                if status is ExternalRefundStatus.FAILED
                else None
            ),
        )
        self.commands.append(command)
        self.receipts[command.idempotency_key] = receipt
        return receipt

    def get_refund(self, *, provider_refund_id: str) -> RefundReceipt:
        for receipt in self.receipts.values():
            if receipt.provider_refund_id == provider_refund_id:
                return receipt
        raise IntegrationRecordNotFoundError(provider_refund_id)


def operation_service(
    session_factory,
    clock,
) -> AfterSalesOperationsService:
    return AfterSalesOperationsService(
        session_factory,
        clock,
    )


def payment_worker(session_factory, clock, adapter):
    return OutboxWorker(
        session_factory,
        adapter,
        clock,
        worker_id="test-worker",
        retry_base_seconds=1,
    )


def prepare_ticket(session_factory) -> str:
    add_order(session_factory)
    add_active_ticket(session_factory)
    return "NO-ticket-existing"


def advance_to_refundable(
    service: AfterSalesOperationsService,
    ticket_no: str,
) -> None:
    service.claim_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="claim",
    )
    service.approve_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        notes="符合退货条件",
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


def test_claim_assigns_operator_and_blocks_other_operators(
    session_factory, clock
) -> None:
    ticket_no = prepare_ticket(session_factory)
    service = operation_service(session_factory, clock)

    claimed = service.claim_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="claim-1",
    )

    assert claimed.assigned_operator_id == "operator-1"
    assert claimed.status == "PENDING_REVIEW"
    with pytest.raises(OperatorPermissionDeniedError):
        service.claim_ticket(
            operator_id="operator-2",
            ticket_no=ticket_no,
            idempotency_key="claim-2",
        )
    with pytest.raises(TicketAssignmentRequiredError):
        service.approve_ticket(
            operator_id="operator-2",
            ticket_no=ticket_no,
            notes="尝试越权审核",
            idempotency_key="approve-2",
        )


def test_supervisor_can_release_an_operator_claim(session_factory, clock) -> None:
    ticket_no = prepare_ticket(session_factory)
    service = operation_service(session_factory, clock)
    service.claim_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="claim",
    )

    released = service.release_ticket(
        operator_id="supervisor-1",
        ticket_no=ticket_no,
        idempotency_key="release",
    )

    assert released.assigned_operator_id is None
    detail = service.get_ticket(
        operator_id="supervisor-1", ticket_no=ticket_no
    )
    assert detail.assigned_operator_id is None


def test_rejection_requires_a_reason_records_review_and_notifies_user(
    session_factory, clock
) -> None:
    ticket_no = prepare_ticket(session_factory)
    service = operation_service(session_factory, clock)
    service.claim_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="claim",
    )

    with pytest.raises(ValueError, match="notes"):
        service.reject_ticket(
            operator_id="operator-1",
            ticket_no=ticket_no,
            notes=" ",
            idempotency_key="reject-invalid",
        )
    rejected = service.reject_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        notes="商品已超过退货期限",
        idempotency_key="reject",
    )

    assert rejected.status == "REJECTED"
    with session_factory() as session:
        review = session.scalar(select(AfterSalesReview))
        notifications = list(session.scalars(select(UserNotification)))
    assert review is not None
    assert review.decision == "REJECTED"
    assert review.notes == "商品已超过退货期限"
    assert len(notifications) == 1
    assert notifications[0].notification_type == "RETURN_REJECTED"
    assert notifications[0].title == "您的退货申请未通过审核"
    assert ticket_no in notifications[0].content
    assert "商品已超过退货期限" not in notifications[0].content
    assert notifications[0].user_id == "user-a"
    assert notifications[0].read_at is None


def test_approval_creates_one_user_notification_with_idempotent_commands(
    session_factory, clock
) -> None:
    ticket_no = prepare_ticket(session_factory)
    service = operation_service(session_factory, clock)
    service.claim_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="claim",
    )

    service.approve_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        notes="审核通过",
        idempotency_key="approve",
    )
    service.approve_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        notes="审核通过",
        idempotency_key="approve",
    )

    with session_factory() as session:
        notifications = list(session.scalars(select(UserNotification)))
    assert len(notifications) == 1
    assert notifications[0].title == "您的退货申请已经通过"
    assert ticket_no in notifications[0].content
    assert notifications[0].user_id == "user-a"
    assert notifications[0].read_at is None


def test_same_idempotency_key_replays_and_different_request_conflicts(
    session_factory, clock
) -> None:
    ticket_no = prepare_ticket(session_factory)
    service = operation_service(session_factory, clock)
    service.claim_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="claim",
    )

    first = service.approve_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        notes="同意退货",
        idempotency_key="approve-1",
    )
    repeated = service.approve_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        notes="同意退货",
        idempotency_key="approve-1",
    )

    assert repeated == first
    with session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(AfterSalesReview)
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(OperatorCommandRecord)
        ) == 2
    with pytest.raises(OperatorIdempotencyConflictError):
        service.approve_ticket(
            operator_id="operator-1",
            ticket_no=ticket_no,
            notes="换了备注",
            idempotency_key="approve-1",
        )


def test_full_workflow_records_every_fact_and_completes_refund(
    session_factory, clock
) -> None:
    ticket_no = prepare_ticket(session_factory)
    payment = LocalPaymentAdapter()
    service = operation_service(session_factory, clock)
    worker = payment_worker(session_factory, clock, payment)
    advance_to_refundable(service, ticket_no)

    queued = service.create_refund(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="refund-1",
    )
    repeated_queued = service.create_refund(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="refund-1",
    )
    summary = worker.run_once()
    completed = service.create_refund(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="refund-1",
    )

    assert queued.status == "REFUNDING"
    assert repeated_queued == queued
    assert summary.delivered == 1
    assert completed.status == "COMPLETED"
    detail = service.get_ticket(
        operator_id="operator-1", ticket_no=ticket_no
    )
    assert detail.review is not None
    assert detail.shipment is not None
    assert detail.inspection is not None
    assert detail.refund is not None
    assert detail.refund.amount_cents == 19900
    assert detail.refund.status == "SUCCEEDED"
    assert len(detail.refund.attempts) == 1
    with session_factory() as session:
        ticket = session.get(AfterSalesTicket, "ticket-existing")
        assert ticket is not None
        assert ticket.status == "COMPLETED"
        assert ticket.completed_at is not None
        assert session.scalar(
            select(func.count()).select_from(ReturnShipment)
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(InspectionRecord)
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(RefundRecord)
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(RefundAttempt)
        ) == 1
        notification_titles = set(
            session.scalars(select(UserNotification.title))
        )
        assert notification_titles == {
            "您的退货申请已经通过",
            "退款已经完成",
        }


def test_refund_failure_can_be_retried_with_a_new_provider_attempt(
    session_factory, clock
) -> None:
    ticket_no = prepare_ticket(session_factory)
    payment = SequencePaymentAdapter(
        [ExternalRefundStatus.FAILED, ExternalRefundStatus.SUCCEEDED]
    )
    service = operation_service(session_factory, clock)
    worker = payment_worker(session_factory, clock, payment)
    advance_to_refundable(service, ticket_no)

    queued = service.create_refund(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="refund-fails",
    )
    worker.run_once()
    failed = service.get_ticket(
        operator_id="operator-1", ticket_no=ticket_no
    )
    retry_queued = service.retry_refund(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="refund-retry",
    )
    worker.run_once()
    retried = service.retry_refund(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="refund-retry",
    )

    assert queued.status == "REFUNDING"
    assert failed.status == "REFUND_FAILED"
    assert retry_queued.status == "REFUNDING"
    assert retried.status == "COMPLETED"
    assert len(payment.commands) == 2
    assert payment.commands[0].idempotency_key != payment.commands[1].idempotency_key
    detail = service.get_ticket(
        operator_id="operator-1", ticket_no=ticket_no
    )
    assert detail.refund is not None
    assert [attempt.status for attempt in detail.refund.attempts] == [
        "FAILED",
        "SUCCEEDED",
    ]


def test_failed_inspection_is_terminal_and_creates_no_refund(
    session_factory, clock
) -> None:
    ticket_no = prepare_ticket(session_factory)
    service = operation_service(session_factory, clock)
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

    failed = service.complete_inspection(
        operator_id="operator-1",
        ticket_no=ticket_no,
        result=InspectionResult.FAILED,
        notes="商品已明显使用",
        idempotency_key="inspect-fail",
    )

    assert failed.status == "INSPECTION_FAILED"
    with session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(RefundRecord)
        ) == 0
        notifications = list(session.scalars(select(UserNotification)))
    failed_notification = next(
        item
        for item in notifications
        if item.notification_type == "INSPECTION_FAILED"
    )
    assert {item.notification_type for item in notifications} == {
        "RETURN_APPROVED",
        "INSPECTION_FAILED",
    }
    assert failed_notification.title == "退回商品未通过质检"
    assert ticket_no in failed_notification.content
    assert "商品已明显使用" not in failed_notification.content
    assert failed_notification.user_id == "user-a"
    assert failed_notification.read_at is None


def test_internal_notes_are_visible_to_operations_but_not_customer_progress(
    session_factory, clock, service
) -> None:
    ticket_no = prepare_ticket(session_factory)
    operations = operation_service(session_factory, clock)
    operations.claim_ticket(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="claim",
    )

    operations.add_internal_note(
        operator_id="operator-1",
        ticket_no=ticket_no,
        content="客户已上传补充凭证，内部核对中",
        idempotency_key="note-1",
    )

    operator_detail = operations.get_ticket(
        operator_id="operator-1", ticket_no=ticket_no
    )
    customer_detail = service.get_return_ticket(
        user_id="user-a", ticket_no=ticket_no
    )
    assert operator_detail.notes[0].content == "客户已上传补充凭证，内部核对中"
    assert all(
        "内部核对" not in entry.label for entry in customer_detail.timeline
    )
    assert customer_detail.timeline == ()


def test_inactive_operator_is_denied(session_factory, clock) -> None:
    ticket_no = prepare_ticket(session_factory)
    service = operation_service(session_factory, clock)
    with session_factory() as session:
        operator = session.get(Operator, "operator-1")
        assert operator is not None
        operator.is_active = False
        session.commit()

    with pytest.raises(OperatorPermissionDeniedError):
        service.claim_ticket(
            operator_id="operator-1",
            ticket_no=ticket_no,
            idempotency_key="claim",
        )


def test_operator_queries_and_commands_are_scoped_to_their_tenant(
    session_factory, clock
) -> None:
    with session_factory() as session:
        session.add(
            Tenant(
                tenant_id="tenant-b",
                display_name="Tenant B",
                is_active=True,
                created_at=clock.now(),
            )
        )
        session.flush()
        session.add(
            User(
                user_id="tenant-b-user",
                tenant_id="tenant-b",
                display_name="Tenant B user",
                created_at=clock.now(),
            )
        )
        session.add(
            Operator(
                operator_id="operator-b",
                tenant_id="tenant-b",
                display_name="Tenant B agent",
                role=OperatorRole.AFTER_SALES_AGENT.value,
                is_active=True,
                created_at=clock.now(),
            )
        )
        session.commit()
    add_order(session_factory, order_id="order-b", user_id="tenant-b-user")
    add_active_ticket(
        session_factory,
        ticket_id="ticket-b",
        idempotency_key="key-b",
        order_id="order-b",
        order_item_id="order-b-item-1",
        user_id="tenant-b-user",
        tenant_id="tenant-b",
    )
    service = operation_service(session_factory, clock)

    assert service.list_tickets(operator_id="operator-1") == []
    visible = service.list_tickets(operator_id="operator-b")
    assert visible[0].ticket_no == "NO-ticket-b"
    with pytest.raises(AfterSalesNotFoundError):
        service.get_ticket(
            operator_id="operator-1",
            ticket_no="NO-ticket-b",
        )
