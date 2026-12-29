import pytest

from app.domain.after_sales import (
    TRANSITIONS,
    AfterSalesAction,
    AfterSalesStatus,
    InvalidAfterSalesTransitionError,
    allowed_actions,
    is_terminal,
    transition_status,
)


@pytest.mark.parametrize(
    ("source", "action", "target"),
    [
        (item.source, item.action, item.target)
        for item in TRANSITIONS
    ],
)
def test_every_documented_transition_resolves_to_its_target(
    source: AfterSalesStatus,
    action: AfterSalesAction,
    target: AfterSalesStatus,
) -> None:
    assert transition_status(source, action) is target


def test_every_action_is_listed_for_its_source_state() -> None:
    for transition in TRANSITIONS:
        assert transition.action in allowed_actions(transition.source)


@pytest.mark.parametrize(
    ("source", "action"),
    [
        (AfterSalesStatus.PENDING_REVIEW, AfterSalesAction.REGISTER_SHIPMENT),
        (AfterSalesStatus.APPROVED_AWAITING_SHIPMENT, AfterSalesAction.APPROVE),
        (AfterSalesStatus.IN_TRANSIT, AfterSalesAction.CANCEL),
        (AfterSalesStatus.COMPLETED, AfterSalesAction.RETRY_REFUND),
    ],
)
def test_illegal_transition_exposes_current_state_and_allowed_actions(
    source: AfterSalesStatus, action: AfterSalesAction
) -> None:
    with pytest.raises(InvalidAfterSalesTransitionError) as error:
        transition_status(source, action)

    assert error.value.current is source
    assert error.value.action is action
    assert error.value.allowed_actions == allowed_actions(source)


@pytest.mark.parametrize(
    "status",
    [
        AfterSalesStatus.COMPLETED,
        AfterSalesStatus.REJECTED,
        AfterSalesStatus.INSPECTION_FAILED,
        AfterSalesStatus.CANCELLED,
    ],
)
def test_terminal_states_have_no_legal_actions(status: AfterSalesStatus) -> None:
    assert is_terminal(status)
    assert not allowed_actions(status)
