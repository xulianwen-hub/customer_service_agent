from app.domain.after_sales import AfterSalesAction, AfterSalesStatus
from app.schemas.commerce import ReturnEligibility


class CommerceError(Exception):
    code = "COMMERCE_ERROR"


class OrderNotFoundError(CommerceError):
    code = "ORDER_NOT_FOUND"


class OrderItemNotFoundError(CommerceError):
    code = "ORDER_ITEM_NOT_FOUND"


class IdempotencyConflictError(CommerceError):
    code = "IDEMPOTENCY_CONFLICT"


class AfterSalesNotFoundError(CommerceError):
    code = "AFTER_SALES_NOT_FOUND"


class ReturnCannotBeCancelledError(CommerceError):
    code = "RETURN_CANNOT_BE_CANCELLED"

    def __init__(self, status: str) -> None:
        super().__init__(f"Return ticket cannot be cancelled while in {status}")
        self.status = status


class AfterSalesConcurrentUpdateError(CommerceError):
    code = "AFTER_SALES_CONCURRENT_UPDATE"


class OperatorNotFoundError(CommerceError):
    code = "OPERATOR_NOT_FOUND"


class OperatorPermissionDeniedError(CommerceError):
    code = "OPERATOR_PERMISSION_DENIED"

    def __init__(self, message: str) -> None:
        super().__init__(message)


class OperatorIdempotencyConflictError(CommerceError):
    code = "OPERATOR_IDEMPOTENCY_CONFLICT"


class OperatorCommandInProgressError(CommerceError):
    code = "OPERATOR_COMMAND_IN_PROGRESS"


class TicketAssignmentRequiredError(CommerceError):
    code = "TICKET_ASSIGNMENT_REQUIRED"


class RefundPreconditionError(CommerceError):
    code = "REFUND_PRECONDITION_FAILED"


class AfterSalesFactMissingError(CommerceError):
    code = "AFTER_SALES_FACT_MISSING"

    def __init__(self, message: str) -> None:
        super().__init__(message)


class OutboxStateConflictError(CommerceError):
    code = "OUTBOX_STATE_CONFLICT"


class NotificationNotFoundError(CommerceError):
    code = "NOTIFICATION_NOT_FOUND"


class DemoModeDisabledError(CommerceError):
    code = "DEMO_MODE_DISABLED"


class DemoDataUnavailableError(CommerceError):
    code = "DEMO_DATA_UNAVAILABLE"


class AfterSalesRejectedError(CommerceError):
    code = "AFTER_SALES_REJECTED"

    def __init__(self, eligibility: ReturnEligibility) -> None:
        super().__init__(eligibility.reason)
        self.eligibility = eligibility


class InvalidAfterSalesTransitionError(CommerceError):
    code = "INVALID_AFTER_SALES_TRANSITION"

    def __init__(
        self,
        current: AfterSalesStatus,
        action: AfterSalesAction,
        allowed_actions: frozenset[AfterSalesAction],
    ) -> None:
        allowed = ", ".join(sorted(item.value for item in allowed_actions)) or "none"
        super().__init__(
            f"Action {action.value} is not allowed from {current.value}; allowed: {allowed}"
        )
        self.current = current
        self.action = action
        self.allowed_actions = allowed_actions
