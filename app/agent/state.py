from langgraph.graph.message import MessagesState
from typing_extensions import TypedDict


class ReturnDraft(TypedDict, total=False):
    order_id: str
    order_item_id: str
    product_name: str
    quantity: int
    reason: str


class AgentState(MessagesState):
    """State shared by the agent's nodes."""

    return_draft: ReturnDraft | None
