from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.models import (
    AfterSalesTicket,
    RefundAttempt,
    RefundRecord,
    UserNotification,
)
from app.services.exceptions import NotificationNotFoundError


@dataclass(frozen=True, slots=True)
class UserNotificationResult:
    notification_id: str
    notification_type: str
    title: str
    content: str
    ticket_no: str | None
    created_at: datetime
    read_at: datetime | None


def record_return_approved_notification(
    session: Session,
    *,
    ticket: AfterSalesTicket,
    occurred_at: datetime,
) -> UserNotification:
    """Create the user-facing approval notice in the approval transaction."""
    dedupe_key = f"return-approved:{ticket.ticket_id}"
    existing = session.scalar(
        select(UserNotification).where(
            UserNotification.dedupe_key == dedupe_key
        )
    )
    if existing is not None:
        return existing
    notification = UserNotification(
        notification_id=str(uuid4()),
        user_id=ticket.user_id,
        tenant_id=ticket.tenant_id,
        ticket_id=ticket.ticket_id,
        notification_type="RETURN_APPROVED",
        title="您的退货申请已经通过",
        content=(
            f"您的退货申请（工单 {ticket.ticket_no}）已经审核通过。"
            "请按页面提示寄回商品，并保留物流信息。"
        ),
        payload={
            "ticket_no": ticket.ticket_no,
            "status": ticket.status,
        },
        dedupe_key=dedupe_key,
        created_at=occurred_at,
        read_at=None,
    )
    session.add(notification)
    return notification


def record_return_rejected_notification(
    session: Session,
    *,
    ticket: AfterSalesTicket,
    occurred_at: datetime,
) -> UserNotification:
    """Create the user-facing rejection notice in the review transaction."""
    dedupe_key = f"return-rejected:{ticket.ticket_id}"
    existing = session.scalar(
        select(UserNotification).where(
            UserNotification.dedupe_key == dedupe_key
        )
    )
    if existing is not None:
        return existing
    notification = UserNotification(
        notification_id=str(uuid4()),
        user_id=ticket.user_id,
        tenant_id=ticket.tenant_id,
        ticket_id=ticket.ticket_id,
        notification_type="RETURN_REJECTED",
        title="您的退货申请未通过审核",
        content=(
            f"您的退货申请（工单 {ticket.ticket_no}）未通过审核，流程已结束。"
            "如有疑问，请联系人工客服。"
        ),
        payload={
            "ticket_no": ticket.ticket_no,
            "status": ticket.status,
        },
        dedupe_key=dedupe_key,
        created_at=occurred_at,
        read_at=None,
    )
    session.add(notification)
    return notification


def record_inspection_failed_notification(
    session: Session,
    *,
    ticket: AfterSalesTicket,
    occurred_at: datetime,
) -> UserNotification:
    """Create the user-facing inspection-failure notice in the inspection transaction."""
    dedupe_key = f"inspection-failed:{ticket.ticket_id}"
    existing = session.scalar(
        select(UserNotification).where(
            UserNotification.dedupe_key == dedupe_key
        )
    )
    if existing is not None:
        return existing
    notification = UserNotification(
        notification_id=str(uuid4()),
        user_id=ticket.user_id,
        tenant_id=ticket.tenant_id,
        ticket_id=ticket.ticket_id,
        notification_type="INSPECTION_FAILED",
        title="退回商品未通过质检",
        content=(
            f"您的退货申请（工单 {ticket.ticket_no}）退回商品未通过质检，流程已结束。"
            "如有疑问，请联系人工客服。"
        ),
        payload={
            "ticket_no": ticket.ticket_no,
            "status": ticket.status,
        },
        dedupe_key=dedupe_key,
        created_at=occurred_at,
        read_at=None,
    )
    session.add(notification)
    return notification


def record_refund_result_notification(
    session: Session,
    *,
    ticket: AfterSalesTicket,
    refund: RefundRecord,
    attempt: RefundAttempt,
    succeeded: bool,
    occurred_at: datetime,
) -> UserNotification:
    """Create an immediate user notice when a refund attempt reaches a terminal state."""
    dedupe_key = (
        f"refund-succeeded:{refund.refund_id}"
        if succeeded
        else f"refund-failed:{refund.refund_id}"
    )
    existing = session.scalar(
        select(UserNotification).where(
            UserNotification.dedupe_key == dedupe_key
        )
    )
    if existing is not None:
        return existing
    amount = f"{refund.amount_cents / 100:.2f} {refund.currency}"
    title = "退款已经完成" if succeeded else "退款处理出现异常"
    content = (
        f"您的退货申请（工单 {ticket.ticket_no}）退款 {amount} 已经完成，"
        "请留意原支付账户的到账信息。"
        if succeeded
        else (
            f"您的退货申请（工单 {ticket.ticket_no}）退款处理出现异常，"
            "售后人员会继续处理，无需重复申请。"
        )
    )
    notification = UserNotification(
        notification_id=str(uuid4()),
        user_id=ticket.user_id,
        tenant_id=ticket.tenant_id,
        ticket_id=ticket.ticket_id,
        notification_type="REFUND_SUCCEEDED" if succeeded else "REFUND_FAILED",
        title=title,
        content=content,
        payload={
            "ticket_no": ticket.ticket_no,
            "attempt_id": attempt.attempt_id,
            "amount_cents": refund.amount_cents,
            "currency": refund.currency,
            "status": "SUCCEEDED" if succeeded else "FAILED",
        },
        dedupe_key=dedupe_key,
        created_at=occurred_at,
        read_at=None,
    )
    session.add(notification)
    return notification


class UserNotificationService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        clock: Clock,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock

    @staticmethod
    def _result(notification: UserNotification) -> UserNotificationResult:
        return UserNotificationResult(
            notification_id=notification.notification_id,
            notification_type=notification.notification_type,
            title=notification.title,
            content=notification.content,
            ticket_no=notification.payload.get("ticket_no"),
            created_at=notification.created_at,
            read_at=notification.read_at,
        )

    def list_notifications(
        self,
        *,
        user_id: str,
        unread_only: bool = True,
        limit: int = 20,
    ) -> list[UserNotificationResult]:
        if limit < 1 or limit > 100:
            raise ValueError("limit must be between 1 and 100")
        with self._session_factory() as session:
            query = select(UserNotification).where(
                UserNotification.user_id == user_id
            )
            if unread_only:
                query = query.where(UserNotification.read_at.is_(None))
            order_by = (
                (
                    UserNotification.created_at.asc(),
                    UserNotification.notification_id.asc(),
                )
                if unread_only
                else (
                    UserNotification.created_at.desc(),
                    UserNotification.notification_id.desc(),
                )
            )
            notifications = list(
                session.scalars(query.order_by(*order_by).limit(limit))
            )
            return [self._result(notification) for notification in notifications]

    def list_unread(
        self,
        *,
        user_id: str,
        limit: int = 20,
    ) -> list[UserNotificationResult]:
        return self.list_notifications(
            user_id=user_id,
            unread_only=True,
            limit=limit,
        )

    def unread_count(self, *, user_id: str) -> int:
        with self._session_factory() as session:
            count = session.scalar(
                select(func.count())
                .select_from(UserNotification)
                .where(
                    UserNotification.user_id == user_id,
                    UserNotification.read_at.is_(None),
                )
            )
            return int(count or 0)

    def mark_read(
        self,
        *,
        user_id: str,
        notification_id: str,
    ) -> UserNotificationResult:
        with self._session_factory() as session:
            with session.begin():
                notification = session.scalar(
                    select(UserNotification).where(
                        UserNotification.notification_id == notification_id,
                        UserNotification.user_id == user_id,
                    )
                )
                if notification is None:
                    raise NotificationNotFoundError(notification_id)
                if notification.read_at is None:
                    notification.read_at = self._clock.now()
                return self._result(notification)
