import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from openai import APIConnectionError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.agent.graph import build_graph
from app.api.service import AgentChatService, latest_reply
from app.core.clock import FrozenClock
from app.db import Base, create_sqlite_engine
from app.demo_data import seed_demo_data
from app.main import create_app
from app.models import AfterSalesTicket
from app.services.local_commerce import LocalCommerceService
from tests.unit.test_agent_graph import ScriptedModel, tool_call

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
HEADERS = {"X-User-Id": "demo-user-a"}
RETURN_ARGS = {
    "order_id": "demo-order-return",
    "order_item_id": "demo-order-return-item-1",
    "quantity": 1,
    "reason": "音质不符合预期",
}


@contextmanager
def api_client(
    model,
) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    engine = create_sqlite_engine("sqlite://")
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    seed_demo_data(session_factory, now=NOW)
    commerce = LocalCommerceService(session_factory, FrozenClock(NOW))
    graph = build_graph(commerce, model, checkpointer=InMemorySaver())
    app = create_app(chat_service=AgentChatService(graph))
    with TestClient(app) as client:
        yield client, session_factory


def parse_events(response: httpx.Response) -> list[tuple[str, dict]]:
    events = []
    for block in response.text.strip().split("\n\n"):
        name = ""
        data = {}
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data = json.loads(line.removeprefix("data: "))
        if name:
            events.append((name, data))
    return events


def ticket_count(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(AfterSalesTicket))


class UnavailableModel:
    def bind_tools(self, tools, **kwargs):
        return self

    def invoke(self, messages, config=None):
        raise APIConnectionError(
            request=httpx.Request("POST", "https://example.com/chat")
        )


def test_health_check() -> None:
    with api_client(ScriptedModel()) as (client, _session_factory):
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_built_frontend_is_served_at_root(tmp_path) -> None:
    frontend = tmp_path / "dist"
    frontend.mkdir()
    (frontend / "index.html").write_text(
        "<html><body>ShopCare frontend</body></html>", encoding="utf-8"
    )
    engine = create_sqlite_engine("sqlite://")
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    seed_demo_data(session_factory, now=NOW)
    commerce = LocalCommerceService(session_factory, FrozenClock(NOW))
    graph = build_graph(
        commerce, ScriptedModel(), checkpointer=InMemorySaver()
    )
    app = create_app(
        chat_service=AgentChatService(graph),
        frontend_dist=frontend,
    )

    with TestClient(app) as client:
        response = client.get("/")
        operations_page = client.get("/ops")
        orders_page = client.get("/orders")
        order_detail_page = client.get("/orders/202600001")
        returns_page = client.get("/returns/R123")
        notifications_page = client.get("/notifications")
        assistant_page = client.get("/assistant")

    assert response.status_code == 200
    assert "ShopCare frontend" in response.text
    assert operations_page.status_code == 200
    assert "ShopCare frontend" in operations_page.text
    for page in (
        orders_page,
        order_detail_page,
        returns_page,
        notifications_page,
        assistant_page,
    ):
        assert page.status_code == 200
        assert "ShopCare frontend" in page.text


def test_chat_requires_a_user_identity() -> None:
    with api_client(ScriptedModel(AIMessage(content="你好"))) as (client, _factory):
        response = client.post("/api/chat", json={"message": "你好"})
    assert response.status_code == 401


def test_chat_rejects_a_blank_message() -> None:
    with api_client(ScriptedModel()) as (client, _factory):
        response = client.post(
            "/api/chat", headers=HEADERS, json={"message": "   "}
        )
    assert response.status_code == 422


def test_chat_returns_a_generated_conversation_id() -> None:
    with api_client(ScriptedModel(AIMessage(content="您好，有什么可以帮您？"))) as (
        client,
        _factory,
    ):
        response = client.post(
            "/api/chat", headers=HEADERS, json={"message": "你好"}
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["reply"] == "您好，有什么可以帮您？"
    assert len(body["conversation_id"]) == 32


def test_chat_continues_the_same_conversation() -> None:
    model = ScriptedModel(
        AIMessage(content="第一条回答"), AIMessage(content="第二条回答")
    )
    with api_client(model) as (client, _factory):
        first = client.post(
            "/api/chat", headers=HEADERS, json={"message": "第一条消息"}
        ).json()
        second = client.post(
            "/api/chat",
            headers=HEADERS,
            json={
                "message": "第二条消息",
                "conversation_id": first["conversation_id"],
            },
        )
    assert second.status_code == 200
    assert second.json()["reply"] == "第二条回答"
    assert any(
        isinstance(message, HumanMessage) and message.content == "第一条消息"
        for message in model.prompts_seen[1]
    )


def test_conversations_with_the_same_client_id_are_scoped_to_the_user() -> None:
    model = ScriptedModel(AIMessage(content="用户 A"), AIMessage(content="用户 B"))
    with api_client(model) as (client, _factory):
        first = client.post(
            "/api/chat",
            headers=HEADERS,
            json={"message": "A 的私密消息", "conversation_id": "shared"},
        )
        second = client.post(
            "/api/chat",
            headers={"X-User-Id": "demo-user-b"},
            json={"message": "B 的消息", "conversation_id": "shared"},
        )
    assert first.status_code == 200
    assert second.status_code == 200
    assert not any(
        isinstance(message, HumanMessage) and message.content == "A 的私密消息"
        for message in model.prompts_seen[1]
    )


def test_pending_confirmation_blocks_a_new_message_and_confirm_creates_one_ticket() -> None:
    model = ScriptedModel(
        tool_call("create_return_ticket", RETURN_ARGS),
        AIMessage(content="退货申请已提交"),
    )
    with api_client(model) as (client, session_factory):
        first = client.post(
            "/api/chat",
            headers=HEADERS,
            json={"message": "我要退订单 demo-order-return 的 1 件耳机"},
        )
        assert first.status_code == 200
        body = first.json()
        assert body["status"] == "awaiting_confirmation"
        assert body["confirmation"]["order_id"] == "demo-order-return"

        blocked = client.post(
            "/api/chat",
            headers=HEADERS,
            json={
                "message": "先回答另一个问题",
                "conversation_id": body["conversation_id"],
            },
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "confirmation_required"

        confirmed = client.post(
            "/api/chat/confirm",
            headers=HEADERS,
            json={"conversation_id": body["conversation_id"], "answer": "confirm"},
        )
        repeated = client.post(
            "/api/chat/confirm",
            headers=HEADERS,
            json={"conversation_id": body["conversation_id"], "answer": "confirm"},
        )
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "completed"
    assert repeated.status_code == 409
    assert repeated.json()["error"]["code"] == "no_pending_confirmation"
    assert ticket_count(session_factory) == 1


def test_cancel_creates_no_ticket() -> None:
    model = ScriptedModel(
        tool_call("create_return_ticket", RETURN_ARGS),
        AIMessage(content="已取消"),
    )
    with api_client(model) as (client, session_factory):
        first = client.post(
            "/api/chat", headers=HEADERS, json={"message": "我要退货"}
        ).json()
        cancelled = client.post(
            "/api/chat/confirm",
            headers=HEADERS,
            json={"conversation_id": first["conversation_id"], "answer": "cancel"},
        )
    assert cancelled.status_code == 200
    assert ticket_count(session_factory) == 0


def test_confirmation_without_a_paused_graph_is_rejected() -> None:
    with api_client(ScriptedModel()) as (client, _factory):
        response = client.post(
            "/api/chat/confirm",
            headers=HEADERS,
            json={"conversation_id": "missing", "answer": "confirm"},
        )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "no_pending_confirmation"


def test_model_failure_is_a_safe_503() -> None:
    with api_client(UnavailableModel()) as (client, _factory):
        response = client.post(
            "/api/chat", headers=HEADERS, json={"message": "你好"}
        )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_unavailable"
    assert "OpenAIConnectionError" not in response.text


def test_stream_model_failure_is_a_safe_error_event() -> None:
    with api_client(UnavailableModel()) as (client, _factory):
        response = client.post(
            "/api/chat/stream", headers=HEADERS, json={"message": "你好"}
        )
    events = parse_events(response)
    assert events[0][0] == "session"
    assert events[-1] == (
        "error",
        {
            "code": "model_unavailable",
            "message": "模型服务暂时不可用，请稍后重试。",
        },
    )
    assert "OpenAIConnectionError" not in response.text


def test_stream_emits_session_content_and_done_events() -> None:
    with api_client(ScriptedModel(AIMessage(content="欢迎使用客服"))) as (
        client,
        _factory,
    ):
        response = client.post(
            "/api/chat/stream", headers=HEADERS, json={"message": "你好"}
        )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_events(response)
    assert events[0][0] == "session"
    assert "".join(
        data["text"] for name, data in events if name == "token"
    ) == "欢迎使用客服"
    assert events[-1] == (
        "done",
        {
            "conversation_id": events[0][1]["conversation_id"],
            "status": "completed",
        },
    )


def test_stream_pauses_and_can_be_resumed() -> None:
    model = ScriptedModel(
        tool_call("create_return_ticket", RETURN_ARGS),
        AIMessage(content="退货申请已提交"),
    )
    with api_client(model) as (client, session_factory):
        paused = client.post(
            "/api/chat/stream", headers=HEADERS, json={"message": "我要退货"}
        )
        paused_events = parse_events(paused)
        assert ("tool_start", {"tool": "create_return_ticket"}) in paused_events
        assert any(name == "confirmation" for name, _data in paused_events)
        assert paused_events[-1][1]["status"] == "awaiting_confirmation"

        conversation_id = paused_events[0][1]["conversation_id"]
        resumed = client.post(
            "/api/chat/confirm/stream",
            headers=HEADERS,
            json={"conversation_id": conversation_id, "answer": "confirm"},
        )
        resumed_events = parse_events(resumed)
    assert any(
        name == "token" and data["text"] == "退货申请已提交"
        for name, data in resumed_events
    )
    assert resumed_events[-1][1]["status"] == "completed"
    assert ticket_count(session_factory) == 1


def test_stream_discards_pre_tool_narration_and_does_not_replay_old_turn() -> None:
    first_turn = AIMessage(content="上一轮已经回答过的问题")
    tool_preamble = AIMessage(
        content="我先帮您查询订单，请问是不是这款，方便告诉我原因吗？",
        tool_calls=[
            {
                "id": "call-get-order-2",
                "name": "get_order",
                "args": {"order_id": "demo-order-return"},
            }
        ],
    )
    model = ScriptedModel(
        first_turn,
        tool_preamble,
        tool_call("create_return_ticket", RETURN_ARGS),
    )
    with api_client(model) as (client, _session_factory):
        first = client.post(
            "/api/chat",
            headers=HEADERS,
            json={"message": "你好"},
        ).json()
        response = client.post(
            "/api/chat/stream",
            headers=HEADERS,
            json={
                "message": "就是这款，不降噪，我不满意",
                "conversation_id": first["conversation_id"],
            },
        )

    events = parse_events(response)
    visible_text = ""
    for name, data in events:
        if name == "token" and isinstance(data.get("text"), str):
            visible_text += data["text"]
        elif name == "assistant_reset":
            visible_text = ""
    assert any(name == "assistant_reset" for name, _data in events)
    assert visible_text == ""
    assert any(name == "confirmation" for name, _data in events)
    assert "上一轮已经回答过的问题" not in response.text


def test_latest_reply_never_returns_a_reply_from_a_previous_user_turn() -> None:
    messages = [
        AIMessage(content="上一轮回复"),
        HumanMessage(content="这一轮"),
        AIMessage(
            content="工具调用前的过渡文字",
            tool_calls=[
                {
                    "id": "call-1",
                    "name": "get_order",
                    "args": {"order_id": "demo-order-return"},
                }
            ],
        ),
        AIMessage(content="", tool_calls=[]),
    ]

    assert latest_reply(messages) == ""


def test_stream_works_with_the_async_sqlite_checkpointer(tmp_path) -> None:
    engine = create_sqlite_engine("sqlite://")
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    seed_demo_data(session_factory, now=NOW)
    commerce = LocalCommerceService(session_factory, FrozenClock(NOW))
    model = ScriptedModel(AIMessage(content="SQLite 流式回答"))
    app = create_app(
        model_factory=lambda: model,
        commerce_factory=lambda: commerce,
        checkpoint_path=tmp_path / "checkpoints.db",
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/chat/stream", headers=HEADERS, json={"message": "你好"}
        )

    events = parse_events(response)
    assert not any(name == "error" for name, _data in events)
    assert any(
        name == "token" and data["text"] == "SQLite 流式回答"
        for name, data in events
    )
