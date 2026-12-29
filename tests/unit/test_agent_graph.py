import types
from datetime import timedelta

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.graph import END

from app.agent.context import RequestContext, current_user_id
from app.agent.graph import build_graph, route_after_model
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.tools import build_tools
from app.services.local_commerce import LocalCommerceService
from tests.unit.factories import NOW, add_logistics_event, add_order

pytestmark = pytest.mark.usefixtures("seed_base")


class ScriptedModel:
    """Stand in for the chat model by returning canned responses in order."""

    def __init__(self, *responses: AIMessage) -> None:
        self._responses = list(responses)
        self.prompts_seen: list[list] = []

    def bind_tools(self, tools, **kwargs):
        return self

    def invoke(self, messages, config=None):
        self.prompts_seen.append(messages)
        return self._responses.pop(0)


def tool_call(name: str, args: dict) -> AIMessage:
    return AIMessage(
        content="", tool_calls=[{"id": f"call-{name}", "name": name, "args": args}]
    )


def run_graph(
    service: LocalCommerceService, model: ScriptedModel, user_id: str = "user-a"
) -> dict:
    graph = build_graph(service, model)
    return graph.invoke(
        {"messages": [{"role": "user", "content": "我的订单怎么样了"}]},
        context=RequestContext(user_id=user_id),
    )


def tool_messages(result: dict) -> list[str]:
    return [
        message.content
        for message in result["messages"]
        if isinstance(message, ToolMessage)
    ]


def test_tools_do_not_expose_the_user_to_the_model(
    service: LocalCommerceService,
) -> None:
    for tool in build_tools(service):
        properties = tool.tool_call_schema.model_json_schema()["properties"]
        assert set(properties) <= {
            "order_id",
            "order_item_id",
            "quantity",
            "reason",
            "ticket_no",
        }


@pytest.mark.parametrize(
    ("user_id", "own_order", "other_order"),
    [("user-a", "order-a", "order-b"), ("user-b", "order-b", "order-a")],
)
def test_orders_are_listed_for_the_context_user_only(
    service: LocalCommerceService,
    session_factory,
    user_id: str,
    own_order: str,
    other_order: str,
) -> None:
    add_order(session_factory, order_id="order-a", user_id="user-a")
    add_order(session_factory, order_id="order-b", user_id="user-b")
    model = ScriptedModel(tool_call("list_orders", {}), AIMessage(content="已为您查到"))
    content = tool_messages(run_graph(service, model, user_id))[0]
    assert own_order in content
    assert other_order not in content


def test_other_users_order_is_not_found(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory, order_id="order-b", user_id="user-b")
    model = ScriptedModel(
        tool_call("get_order", {"order_id": "order-b"}), AIMessage(content="没有查到")
    )
    assert tool_messages(run_graph(service, model)) == ["未找到订单 order-b。"]


def test_logistics_lists_the_newest_event_first(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory)
    add_logistics_event(
        session_factory,
        event_id="event-1",
        status="SHIPPED",
        occurred_at=NOW - timedelta(days=2),
    )
    add_logistics_event(
        session_factory,
        event_id="event-2",
        status="STALLED",
        occurred_at=NOW - timedelta(days=1),
    )
    model = ScriptedModel(
        tool_call("get_logistics", {"order_id": "order-1"}), AIMessage(content="好的")
    )
    content = tool_messages(run_graph(service, model))[0]
    assert content.index("STALLED") < content.index("SHIPPED")


def test_graph_runs_model_tools_then_model(
    service: LocalCommerceService, session_factory
) -> None:
    add_order(session_factory)
    model = ScriptedModel(
        tool_call("get_order", {"order_id": "order-1"}), AIMessage(content="已查到")
    )
    graph = build_graph(service, model)
    updates = list(
        graph.stream(
            {"messages": [{"role": "user", "content": "查一下订单 order-1"}]},
            stream_mode="updates",
            context=RequestContext(user_id="user-a"),
        )
    )
    assert [node for update in updates for node in update] == [
        "agent",
        "tools",
        "agent",
    ]
    assert isinstance(model.prompts_seen[1][-1], ToolMessage)
    assert updates[-1]["agent"]["messages"][-1].content == "已查到"


def test_graph_finishes_when_the_model_answers_directly(
    service: LocalCommerceService,
) -> None:
    model = ScriptedModel(AIMessage(content="我只能帮助查询订单和物流。"))
    result = run_graph(service, model)
    assert result["messages"][-1].content == "我只能帮助查询订单和物流。"
    assert model.prompts_seen[0][0].content == SYSTEM_PROMPT


def test_prompt_requires_return_confirmation_to_happen_inside_the_tool() -> None:
    assert "退货申请优先调用 prepare_return" in SYSTEM_PROMPT
    assert "确认环节由工具内置的 interrupt 完成" in SYSTEM_PROMPT
    assert "不得再次查询订单" in SYSTEM_PROMPT
    assert "也不得重复询问是否就是这件商品或再次询问原因" in SYSTEM_PROMPT


def test_prompt_does_not_register_a_handoff_without_the_users_consent() -> None:
    assert "不能只因为发现物流异常就主动登记转人工" in SYSTEM_PROMPT
    assert "等用户明确同意后再调用" in SYSTEM_PROMPT


def test_prompt_requires_status_lookup_and_confirmed_cancellation() -> None:
    assert "必须调用 get_return_status" in SYSTEM_PROMPT
    assert "用户确认前不得创建撤销结果" in SYSTEM_PROMPT


def test_prompt_pins_the_active_policy_version() -> None:
    assert "当前售后政策版本：returns-2026.1" in SYSTEM_PROMPT


def test_route_after_model_follows_tool_calls() -> None:
    assert route_after_model({"messages": [tool_call("list_orders", {})]}) == "tools"
    assert route_after_model({"messages": [AIMessage(content="你好")]}) == END


def test_tool_refuses_to_run_without_a_user() -> None:
    with pytest.raises(RuntimeError):
        current_user_id(types.SimpleNamespace(context=None))
    with pytest.raises(RuntimeError):
        current_user_id(types.SimpleNamespace(context={}))
