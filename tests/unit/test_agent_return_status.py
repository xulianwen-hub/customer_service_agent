import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.agent.confirmations import CANCELLED, CONFIRMED
from app.agent.context import RequestContext
from app.agent.graph import build_graph
from app.models import AfterSalesTicket
from tests.unit.factories import add_active_ticket, add_order
from tests.unit.test_agent_graph import ScriptedModel, tool_call, tool_messages

pytestmark = pytest.mark.usefixtures("seed_base")

CONTEXT = RequestContext(user_id="user-a")
CONFIG = {"configurable": {"thread_id": "status-thread"}}


def test_status_tool_lists_tickets_for_the_context_user(
    service, session_factory
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)
    model = ScriptedModel(
        tool_call("get_return_status", {}),
        AIMessage(content="您的退货正在待审核"),
    )

    graph = build_graph(service, model, checkpointer=InMemorySaver())
    result = graph.invoke(
        {"messages": [{"role": "user", "content": "我的退货怎么样了"}]},
        CONFIG,
        context=CONTEXT,
    )

    content = tool_messages(result)[0]
    assert "NO-ticket-existing" in content
    assert "待审核" in content
    assert "撤销" in content


def test_status_tool_does_not_reveal_another_users_ticket(
    service, session_factory
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)
    model = ScriptedModel(
        tool_call("get_return_status", {"ticket_no": "NO-ticket-existing"}),
        AIMessage(content="未找到"),
    )

    graph = build_graph(service, model, checkpointer=InMemorySaver())
    result = graph.invoke(
        {"messages": [{"role": "user", "content": "查这个工单"}]},
        CONFIG,
        context=RequestContext(user_id="user-b"),
    )

    assert "未找到退货工单" in tool_messages(result)[0]


def test_cancel_tool_pauses_and_confirmed_resume_cancels_ticket(
    service, session_factory
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)
    model = ScriptedModel(
        tool_call(
            "cancel_return_ticket",
            {"ticket_no": "NO-ticket-existing"},
        ),
        AIMessage(content="退货申请已撤销"),
    )
    graph = build_graph(service, model, checkpointer=InMemorySaver())

    graph.invoke(
        {"messages": [{"role": "user", "content": "帮我撤销这个退货"}]},
        CONFIG,
        context=CONTEXT,
    )
    interrupt = graph.get_state(CONFIG).tasks[0].interrupts[0].value
    assert interrupt["action"] == "cancel_return_ticket"
    assert interrupt["ticket_no"] == "NO-ticket-existing"
    assert interrupt["quantity"] == 1
    assert "撤销当前退货申请" in interrupt["reason"]

    result = graph.invoke(Command(resume=CONFIRMED), CONFIG, context=CONTEXT)
    with session_factory() as session:
        ticket = session.get(AfterSalesTicket, "ticket-existing")
    assert ticket is not None
    assert ticket.status == "CANCELLED"
    assert "已撤销" in tool_messages(result)[0]


def test_cancel_tool_keeps_ticket_when_user_declines(
    service, session_factory
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)
    model = ScriptedModel(
        tool_call(
            "cancel_return_ticket",
            {"ticket_no": "NO-ticket-existing"},
        ),
        AIMessage(content="退货申请保持不变"),
    )
    graph = build_graph(service, model, checkpointer=InMemorySaver())
    graph.invoke(
        {"messages": [{"role": "user", "content": "我想撤销"}]},
        CONFIG,
        context=CONTEXT,
    )

    result = graph.invoke(Command(resume=CANCELLED), CONFIG, context=CONTEXT)

    with session_factory() as session:
        ticket = session.get(AfterSalesTicket, "ticket-existing")
    assert ticket is not None
    assert ticket.status == "PENDING_REVIEW"
    assert "保持不变" in tool_messages(result)[0]
