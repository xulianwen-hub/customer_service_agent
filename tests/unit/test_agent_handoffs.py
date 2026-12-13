import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select

from app.agent.context import RequestContext
from app.agent.graph import build_graph
from app.models import HandoffRequest
from tests.unit.test_agent_graph import ScriptedModel, tool_call, tool_messages

pytestmark = pytest.mark.usefixtures("seed_base")


def test_transfer_is_recorded_for_the_user_and_conversation(
    service, session_factory
) -> None:
    call = tool_call("transfer_to_human", {"reason": "物流长时间没有更新"})
    model = ScriptedModel(call, AIMessage(content="已为您转接"))
    graph = build_graph(service, model, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "t-handoff"}}
    context = RequestContext(user_id="user-a")
    inputs = {"messages": [{"role": "user", "content": "转人工"}]}
    result = graph.invoke(inputs, config, context=context)

    with session_factory() as session:
        request = session.scalar(select(HandoffRequest))
    assert (request.user_id, request.thread_id, request.status) == (
        "user-a",
        "t-handoff",
        "PENDING",
    )
    assert request.request_no in tool_messages(result)[0]


def test_handoff_needs_a_reason(service) -> None:
    with pytest.raises(ValueError):
        service.create_handoff(user_id="user-a", thread_id="t-1", reason="  ")
