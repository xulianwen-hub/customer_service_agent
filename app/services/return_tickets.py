from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import AfterSalesTicket
from app.schemas.commerce import AfterSalesTicketResult
from app.services.exceptions import AfterSalesRejectedError, IdempotencyConflictError
from app.services.returns import ReturnEligibilityService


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
                    ticket = AfterSalesTicket(
                        ticket_id=str(uuid4()),
                        ticket_no=f"R{now:%Y%m%d%H%M%S}{uuid4().hex[:8].upper()}",
                        user_id=user_id,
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
                    )
                    session.add(ticket)
                    session.flush()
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
