from langgraph.prebuilt.tool_node import ToolRuntime
from typing_extensions import TypedDict

from app.agent.state import AgentState


class RequestContext(TypedDict):
    """Data supplied by the caller for one request.

    The model can neither see nor change it, so it is the right place for the
    identity a query runs as.
    """

    user_id: str


def current_user_id(runtime: ToolRuntime[RequestContext, AgentState]) -> str:
    """Return the user on whose behalf a tool is running."""
    user_id = (runtime.context or {}).get("user_id")
    if not user_id:
        raise RuntimeError("The request has no user_id, so the query was refused")
    return user_id
