"""The agreement between the graph and whoever runs it about a confirmation.

A tool that is about to change data pauses with a request built here. The caller
shows the request to the person, then resumes the graph with one of the answers.
"""

from dataclasses import dataclass

CONFIRMED = "confirm"
CANCELLED = "cancel"

YES_ANSWERS = {"是", "确认", "确定", "同意", "好", "y", "yes"}
NO_ANSWERS = {"否", "不", "取消", "不要", "n", "no"}


@dataclass(frozen=True, slots=True)
class ReturnRequest:
    """A return application that is waiting for the customer's confirmation."""

    order_id: str
    product_name: str
    quantity: int
    reason: str

    def as_payload(self) -> dict:
        """Return the request as the graph hands it to the caller."""
        return {
            "action": "create_return_ticket",
            "order_id": self.order_id,
            "product_name": self.product_name,
            "quantity": self.quantity,
            "reason": self.reason,
            "question": "是否提交以上退货申请？",
        }


@dataclass(frozen=True, slots=True)
class CancelReturnRequest:
    """A submitted return that is waiting for cancellation confirmation."""

    ticket_no: str
    order_id: str
    product_name: str
    quantity: int
    current_status: str

    def as_payload(self) -> dict:
        return {
            "action": "cancel_return_ticket",
            "ticket_no": self.ticket_no,
            "order_id": self.order_id,
            "product_name": self.product_name,
            "quantity": self.quantity,
            "reason": f"撤销当前退货申请（{self.current_status}）",
            "current_status": self.current_status,
            "question": "是否撤销这条退货申请？撤销后不能恢复。",
        }


def parse_answer(text: str) -> str | None:
    """Map what a person typed to an answer, or None when it is neither."""
    answer = text.strip().lower()
    if answer in YES_ANSWERS:
        return CONFIRMED
    if answer in NO_ANSWERS:
        return CANCELLED
    return None
