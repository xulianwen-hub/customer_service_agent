from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class AfterSalesStatus(StrEnum):
    """The durable state of an ordinary return ticket."""

    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED_AWAITING_SHIPMENT = "APPROVED_AWAITING_SHIPMENT"
    IN_TRANSIT = "IN_TRANSIT"
    RECEIVED = "RECEIVED"
    INSPECTING = "INSPECTING"
    REFUNDING = "REFUNDING"
    REFUND_FAILED = "REFUND_FAILED"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"
    INSPECTION_FAILED = "INSPECTION_FAILED"
    CANCELLED = "CANCELLED"


class AfterSalesAction(StrEnum):
    """Commands that can be applied by an authorized business service."""

    SUBMIT_RETURN = "SUBMIT_RETURN"
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    CANCEL = "CANCEL"
    REGISTER_SHIPMENT = "REGISTER_SHIPMENT"
    MARK_RECEIVED = "MARK_RECEIVED"
    BEGIN_INSPECTION = "BEGIN_INSPECTION"
    PASS_INSPECTION = "PASS_INSPECTION"
    FAIL_INSPECTION = "FAIL_INSPECTION"
    REFUND_SUCCEEDED = "REFUND_SUCCEEDED"
    REFUND_FAILED = "REFUND_FAILED"
    RETRY_REFUND = "RETRY_REFUND"


class AfterSalesActorType(StrEnum):
    USER = "USER"
    OPERATOR = "OPERATOR"
    SYSTEM = "SYSTEM"


class ReturnShipmentStatus(StrEnum):
    CREATED = "CREATED"
    IN_TRANSIT = "IN_TRANSIT"
    RECEIVED = "RECEIVED"
    EXCEPTION = "EXCEPTION"
    CANCELLED = "CANCELLED"


class InspectionResult(StrEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"


class RefundStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


TERMINAL_STATUSES = frozenset(
    {
        AfterSalesStatus.COMPLETED,
        AfterSalesStatus.REJECTED,
        AfterSalesStatus.INSPECTION_FAILED,
        AfterSalesStatus.CANCELLED,
    }
)


@dataclass(frozen=True, slots=True)
class Transition:
    action: AfterSalesAction
    source: AfterSalesStatus
    target: AfterSalesStatus


TRANSITIONS = (
    Transition(
        AfterSalesAction.APPROVE,
        AfterSalesStatus.PENDING_REVIEW,
        AfterSalesStatus.APPROVED_AWAITING_SHIPMENT,
    ),
    Transition(
        AfterSalesAction.REJECT,
        AfterSalesStatus.PENDING_REVIEW,
        AfterSalesStatus.REJECTED,
    ),
    Transition(
        AfterSalesAction.CANCEL,
        AfterSalesStatus.PENDING_REVIEW,
        AfterSalesStatus.CANCELLED,
    ),
    Transition(
        AfterSalesAction.CANCEL,
        AfterSalesStatus.APPROVED_AWAITING_SHIPMENT,
        AfterSalesStatus.CANCELLED,
    ),
    Transition(
        AfterSalesAction.REGISTER_SHIPMENT,
        AfterSalesStatus.APPROVED_AWAITING_SHIPMENT,
        AfterSalesStatus.IN_TRANSIT,
    ),
    Transition(
        AfterSalesAction.MARK_RECEIVED,
        AfterSalesStatus.IN_TRANSIT,
        AfterSalesStatus.RECEIVED,
    ),
    Transition(
        AfterSalesAction.BEGIN_INSPECTION,
        AfterSalesStatus.RECEIVED,
        AfterSalesStatus.INSPECTING,
    ),
    Transition(
        AfterSalesAction.PASS_INSPECTION,
        AfterSalesStatus.INSPECTING,
        AfterSalesStatus.REFUNDING,
    ),
    Transition(
        AfterSalesAction.FAIL_INSPECTION,
        AfterSalesStatus.INSPECTING,
        AfterSalesStatus.INSPECTION_FAILED,
    ),
    Transition(
        AfterSalesAction.REFUND_SUCCEEDED,
        AfterSalesStatus.REFUNDING,
        AfterSalesStatus.COMPLETED,
    ),
    Transition(
        AfterSalesAction.REFUND_FAILED,
        AfterSalesStatus.REFUNDING,
        AfterSalesStatus.REFUND_FAILED,
    ),
    Transition(
        AfterSalesAction.RETRY_REFUND,
        AfterSalesStatus.REFUND_FAILED,
        AfterSalesStatus.REFUNDING,
    ),
)

_TRANSITIONS_BY_SOURCE_ACTION = {
    (transition.source, transition.action): transition.target
    for transition in TRANSITIONS
}


class InvalidAfterSalesTransitionError(ValueError):
    """Raised when an action is not legal for the current ticket state."""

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


def allowed_actions(status: AfterSalesStatus) -> frozenset[AfterSalesAction]:
    """Return the complete set of actions legal in a ticket state."""
    return frozenset(
        action
        for source, action in _TRANSITIONS_BY_SOURCE_ACTION
        if source == status
    )


def transition_status(
    current: AfterSalesStatus, action: AfterSalesAction
) -> AfterSalesStatus:
    """Resolve one controlled state transition without touching persistence."""
    try:
        return _TRANSITIONS_BY_SOURCE_ACTION[(current, action)]
    except KeyError as error:
        raise InvalidAfterSalesTransitionError(
            current, action, allowed_actions(current)
        ) from error


def is_terminal(status: AfterSalesStatus) -> bool:
    return status in TERMINAL_STATUSES


@dataclass(frozen=True, slots=True)
class TransitionAudit:
    """Details accepted by the workflow service for an append-only audit event."""

    actor_type: AfterSalesActorType
    actor_id: str
    details: Mapping[str, Any]

    def __post_init__(self) -> None:
        if not self.actor_id.strip():
            raise ValueError("actor_id must not be blank")
