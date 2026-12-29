from dataclasses import asdict
from datetime import datetime

from sqlalchemy.orm import Session

from app.domain.after_sales import (
    AfterSalesAction,
    AfterSalesActorType,
    AfterSalesStatus,
    TransitionAudit,
)
from app.domain.operations import OperatorCommandStatus, RefundAttemptStatus
from app.integrations.contracts import ExternalRefundStatus, RefundReceipt
from app.models import (
    AfterSalesTicket,
    OperatorCommandRecord,
    RefundAttempt,
    RefundRecord,
)
from app.schemas.operations import OperatorCommandResult
from app.services.after_sales_workflow import apply_after_sales_transition
from app.services.notifications import record_refund_result_notification


def apply_refund_receipt(
    session: Session,
    *,
    attempt: RefundAttempt,
    refund: RefundRecord,
    ticket: AfterSalesTicket,
    command: OperatorCommandRecord,
    receipt: RefundReceipt,
    occurred_at: datetime,
) -> OperatorCommandResult:
    """Apply one provider result to the refund aggregate exactly once."""
    if attempt.status in {
        RefundAttemptStatus.SUCCEEDED.value,
        RefundAttemptStatus.FAILED.value,
    }:
        if command.response_payload is not None:
            return OperatorCommandResult(**command.response_payload)
        return OperatorCommandResult(
            operation=command.operation,
            ticket_no=ticket.ticket_no,
            status=ticket.status,
            assigned_operator_id=ticket.assigned_operator_id,
            ticket_version=ticket.version_id,
            entity_id=refund.refund_id,
            message="支付结果已经确定，忽略迟到的回调。",
        )

    attempt.provider_refund_id = receipt.provider_refund_id
    attempt.failure_code = receipt.failure_code
    attempt.failure_message = receipt.failure_message
    attempt.updated_at = occurred_at
    if receipt.provider_refund_id is not None:
        refund.provider_refund_id = receipt.provider_refund_id
    refund.failure_code = receipt.failure_code
    refund.failure_message = receipt.failure_message
    refund.updated_at = occurred_at

    transition_audit = TransitionAudit(
        actor_type=AfterSalesActorType.SYSTEM,
        actor_id="refund-worker",
        details={"attempt_id": attempt.attempt_id},
    )
    if receipt.status is ExternalRefundStatus.SUCCEEDED:
        attempt.status = RefundAttemptStatus.SUCCEEDED.value
        attempt.completed_at = occurred_at
        refund.status = "SUCCEEDED"
        refund.completed_at = occurred_at
        if ticket.status == AfterSalesStatus.REFUNDING.value:
            apply_after_sales_transition(
                session,
                ticket,
                AfterSalesAction.REFUND_SUCCEEDED,
                occurred_at=occurred_at,
                audit=transition_audit,
            )
        record_refund_result_notification(
            session,
            ticket=ticket,
            refund=refund,
            attempt=attempt,
            succeeded=True,
            occurred_at=occurred_at,
        )
        message = "退款已完成。"
        terminal_command = True
    elif receipt.status is ExternalRefundStatus.FAILED:
        attempt.status = RefundAttemptStatus.FAILED.value
        attempt.completed_at = occurred_at
        refund.status = "FAILED"
        if ticket.status == AfterSalesStatus.REFUNDING.value:
            apply_after_sales_transition(
                session,
                ticket,
                AfterSalesAction.REFUND_FAILED,
                occurred_at=occurred_at,
                audit=transition_audit,
            )
        record_refund_result_notification(
            session,
            ticket=ticket,
            refund=refund,
            attempt=attempt,
            succeeded=False,
            occurred_at=occurred_at,
        )
        message = "退款处理失败，可排查后重试。"
        terminal_command = True
    else:
        attempt.status = RefundAttemptStatus.PROCESSING.value
        refund.status = "PROCESSING"
        message = "支付渠道正在处理退款。"
        terminal_command = False

    session.flush()
    result = OperatorCommandResult(
        operation=command.operation,
        ticket_no=ticket.ticket_no,
        status=ticket.status,
        assigned_operator_id=ticket.assigned_operator_id,
        ticket_version=ticket.version_id,
        entity_id=refund.refund_id,
        message=message,
    )
    if terminal_command:
        command.status = OperatorCommandStatus.COMPLETED.value
        command.response_payload = asdict(result)
        command.completed_at = occurred_at
    return result
