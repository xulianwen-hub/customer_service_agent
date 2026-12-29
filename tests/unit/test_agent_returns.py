import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from sqlalchemy import func, select

from app.agent.confirmations import CANCELLED, CONFIRMED
from app.agent.context import RequestContext
from app.agent.graph import build_graph
from app.models import AfterSalesTicket
from tests.unit.factories import add_order
from tests.unit.test_agent_graph import ScriptedModel, tool_call, tool_messages

pytestmark = pytest.mark.usefixtures("seed_base")

context = RequestContext(user_id="user-a")
config = {"configurable": {"thread_id": "t-return"}}

RETURN_ARGS = {
    "order_id": "order-1",
    "order_item_id": "order-1-item-1",
    "quantity": 1,
    "reason": "音质不符合预期",
}


def ticket_count(session_factory) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(AfterSalesTicket))


def ask_to_return(service, model: ScriptedModel) -> CompiledStateGraph:
    """Run one turn in which the model asks to create a ticket; return the graph."""
    graph = build_graph(service, model, checkpointer=InMemorySaver())
    inputs = {"messages": [{"role": "user", "content": "我要退货"}]}
    graph.invoke(inputs, config, context=context)
    return graph


def test_graph_pauses_before_creating_a_ticket(service, session_factory) -> None:
    add_order(session_factory)
    model = ScriptedModel(tool_call("create_return_ticket", RETURN_ARGS))
    graph = ask_to_return(service, model)
    assert ticket_count(session_factory) == 0
    request = graph.get_state(config).tasks[0].interrupts[0].value
    assert request["order_id"] == "order-1"
    assert request["product_name"] == "Product SKU-EAR-001"
    assert request["reason"] == "音质不符合预期"


def test_ticket_is_created_only_after_confirmation(service, session_factory) -> None:
    add_order(session_factory)
    model = ScriptedModel(
        tool_call("create_return_ticket", RETURN_ARGS), AIMessage(content="已提交")
    )
    graph = ask_to_return(service, model)
    result = graph.invoke(Command(resume=CONFIRMED), config, context=context)
    assert ticket_count(session_factory) == 1
    assert "退货申请已提交，工单号 R" in tool_messages(result)[0]
    assert result["messages"][-1].content == "已提交"


def test_cancelling_creates_no_ticket(service, session_factory) -> None:
    add_order(session_factory)
    model = ScriptedModel(
        tool_call("create_return_ticket", RETURN_ARGS), AIMessage(content="已取消")
    )
    graph = ask_to_return(service, model)
    result = graph.invoke(Command(resume=CANCELLED), config, context=context)
    assert ticket_count(session_factory) == 0
    assert "用户取消了" in tool_messages(result)[0]


def test_resuming_without_an_answer_creates_no_ticket(
    service, session_factory
) -> None:
    add_order(session_factory)
    model = ScriptedModel(tool_call("create_return_ticket", RETURN_ARGS))
    graph = ask_to_return(service, model)
    # Resume without an answer: the tool must not get past its confirmation.
    graph.invoke(None, config, context=context)
    assert ticket_count(session_factory) == 0
    assert graph.get_state(config).tasks[0].interrupts


def test_confirming_the_same_application_twice_creates_one_ticket(
    service, session_factory
) -> None:
    add_order(session_factory)
    call = tool_call("create_return_ticket", RETURN_ARGS)
    model = ScriptedModel(call, AIMessage(content="已提交"), call, AIMessage(content="已提交"))
    graph = ask_to_return(service, model)
    graph.invoke(Command(resume=CONFIRMED), config, context=context)
    inputs = {"messages": [{"role": "user", "content": "再提交一次"}]}
    graph.invoke(inputs, config, context=context)
    graph.invoke(Command(resume=CONFIRMED), config, context=context)
    assert ticket_count(session_factory) == 1


def test_ineligible_application_never_reaches_a_confirmation(
    service, session_factory
) -> None:
    add_order(session_factory, status="SHIPPED", delivered_days_ago=None)
    model = ScriptedModel(
        tool_call("create_return_ticket", RETURN_ARGS), AIMessage(content="无法办理")
    )
    result = ask_to_return(service, model).get_state(config).values
    assert ticket_count(session_factory) == 0
    assert "当前订单状态不支持退货" in tool_messages(result)[0]


def test_eligibility_tool_explains_why_an_application_is_refused(
    service, session_factory
) -> None:
    item_id = add_order(session_factory, sku_id="SKU-CUSTOM-001")
    args = {**RETURN_ARGS, "order_item_id": item_id}
    model = ScriptedModel(
        tool_call("check_return_eligibility", args), AIMessage(content="不能退")
    )
    graph = build_graph(service, model, checkpointer=InMemorySaver())
    inputs = {"messages": [{"role": "user", "content": "这个能退吗"}]}
    result = graph.invoke(inputs, config, context=context)
    assert "该商品不支持七天无理由退货" in tool_messages(result)[0]


def test_order_details_include_the_item_id_the_return_tools_need(
    service, session_factory
) -> None:
    # Without the item id in the order details, the model can only guess it.
    add_order(session_factory)
    call = tool_call("get_order", {"order_id": "order-1"})
    model = ScriptedModel(call, AIMessage(content="好的"))
    graph = build_graph(service, model, checkpointer=InMemorySaver())
    inputs = {"messages": [{"role": "user", "content": "查一下订单 order-1"}]}
    result = graph.invoke(inputs, config, context=context)
    assert "商品编号 order-1-item-1" in tool_messages(result)[0]


def test_prepare_return_persists_a_draft_then_creates_only_after_confirmation(
    service, session_factory
) -> None:
    add_order(session_factory)
    model = ScriptedModel(
        tool_call(
            "prepare_return",
            {
                "order_id": "order-1",
                "order_item_id": "order-1-item-1",
                "quantity": 1,
            },
        ),
        AIMessage(content="请说明退货原因"),
        tool_call("prepare_return", {"reason": "商品不符合预期"}),
        AIMessage(content="已提交"),
    )
    graph = build_graph(service, model, checkpointer=InMemorySaver())

    graph.invoke(
        {"messages": [{"role": "user", "content": "我要退蓝牙耳机"}]},
        config,
        context=context,
    )
    first_state = graph.get_state(config).values
    assert first_state["return_draft"]["order_id"] == "order-1"
    assert first_state["return_draft"]["order_item_id"] == "order-1-item-1"
    assert first_state["return_draft"]["quantity"] == 1
    assert ticket_count(session_factory) == 0

    graph.invoke(
        {"messages": [{"role": "user", "content": "商品不符合预期"}]},
        config,
        context=context,
    )
    request = graph.get_state(config).tasks[0].interrupts[0].value
    assert request["order_id"] == "order-1"
    assert request["reason"] == "商品不符合预期"
    assert "order-1-item-1" in model.prompts_seen[-1][0].content

    result = graph.invoke(Command(resume=CONFIRMED), config, context=context)
    assert ticket_count(session_factory) == 1
    assert result["return_draft"] is None
    assert result["messages"][-1].content == "已提交"
