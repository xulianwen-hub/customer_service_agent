from typing import Protocol

from app.schemas.commerce import (
    AfterSalesTicketResult,
    HandoffRequestResult,
    LogisticsDetail,
    OrderDetail,
    OrderSummary,
    ReturnEligibility,
)


class CommerceService(Protocol):
    def list_orders(self, *, user_id: str) -> list[OrderSummary]: ...
    def get_order(self, *, user_id: str, order_id: str) -> OrderDetail: ...
    def get_logistics(self, *, user_id: str, order_id: str) -> LogisticsDetail: ...

    def check_return_eligibility(
        self, *, user_id: str, order_id: str, order_item_id: str, quantity: int
    ) -> ReturnEligibility: ...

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
    ) -> AfterSalesTicketResult: ...

    def create_handoff(
        self, *, user_id: str, thread_id: str, reason: str
    ) -> HandoffRequestResult: ...
