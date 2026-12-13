from app.schemas.commerce import ReturnEligibility


class CommerceError(Exception):
    code = "COMMERCE_ERROR"


class OrderNotFoundError(CommerceError):
    code = "ORDER_NOT_FOUND"


class OrderItemNotFoundError(CommerceError):
    code = "ORDER_ITEM_NOT_FOUND"


class IdempotencyConflictError(CommerceError):
    code = "IDEMPOTENCY_CONFLICT"


class AfterSalesRejectedError(CommerceError):
    code = "AFTER_SALES_REJECTED"

    def __init__(self, eligibility: ReturnEligibility) -> None:
        super().__init__(eligibility.reason)
        self.eligibility = eligibility
