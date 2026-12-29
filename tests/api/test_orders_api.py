from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph
from app.api.service import AgentChatService
from app.main import create_app
from tests.unit.factories import add_active_ticket, add_logistics_event, add_order
from tests.unit.test_agent_graph import ScriptedModel

pytestmark = pytest.mark.usefixtures("seed_base")

HEADERS_A = {"X-User-Id": "user-a"}
HEADERS_B = {"X-User-Id": "user-b"}


@contextmanager
def orders_api_client(service):
    graph = build_graph(service, ScriptedModel(), checkpointer=InMemorySaver())
    app = create_app(
        chat_service=AgentChatService(graph),
        commerce_service=service,
        start_outbox_worker=False,
    )
    with TestClient(app) as client:
        yield client


def test_order_list_detail_and_logistics_are_owned_by_the_current_user(
    service, session_factory
) -> None:
    add_order(session_factory, order_id="order-1", user_id="user-a")
    add_order(session_factory, order_id="order-2", user_id="user-b")
    add_logistics_event(
        session_factory,
        event_id="logistics-1",
        order_id="order-1",
        status="DELIVERED",
        occurred_at=service._clock.now(),
    )

    with orders_api_client(service) as client:
        listed = client.get("/api/orders", headers=HEADERS_A)
        detail = client.get("/api/orders/order-1", headers=HEADERS_A)
        logistics = client.get(
            "/api/orders/order-1/logistics",
            headers=HEADERS_A,
        )
        other_detail = client.get("/api/orders/order-1", headers=HEADERS_B)
        missing = client.get("/api/orders/order-2", headers=HEADERS_A)
        unauthorized = client.get("/api/orders")

    assert listed.status_code == 200
    assert [order["order_id"] for order in listed.json()["orders"]] == ["order-1"]
    assert listed.json()["orders"][0]["item_count"] == 1
    assert listed.json()["orders"][0]["total_quantity"] == 2

    assert detail.status_code == 200
    assert detail.json()["order_id"] == "order-1"
    assert detail.json()["items"][0]["product_name"] == "Product SKU-EAR-001"
    assert detail.json()["items"][0]["unit_price_cents"] == 19900

    assert logistics.status_code == 200
    assert logistics.json()["current_status"] == "DELIVERED"
    assert logistics.json()["events"][0]["location"] == "苏州转运中心"

    assert other_detail.status_code == 404
    assert other_detail.json()["error"]["code"] == "order_not_found"
    assert missing.status_code == 404
    assert unauthorized.status_code == 401


def test_return_eligibility_is_checked_for_the_owned_item(
    service, session_factory
) -> None:
    item_id = add_order(session_factory, order_id="order-1", user_id="user-a")

    with orders_api_client(service) as client:
        eligible = client.get(
            f"/api/orders/order-1/items/{item_id}/return-eligibility",
            headers=HEADERS_A,
            params={"quantity": 1},
        )
        other = client.get(
            f"/api/orders/order-1/items/{item_id}/return-eligibility",
            headers=HEADERS_B,
        )
        add_active_ticket(session_factory, order_item_id=item_id, quantity=2)
        blocked = client.get(
            f"/api/orders/order-1/items/{item_id}/return-eligibility",
            headers=HEADERS_A,
            params={"quantity": 1},
        )

    assert eligible.status_code == 200
    assert eligible.json()["eligible"] is True
    assert eligible.json()["code"] == "ELIGIBLE"
    assert eligible.json()["max_returnable_quantity"] == 2
    assert other.status_code == 404
    assert blocked.status_code == 200
    assert blocked.json()["eligible"] is False
    assert blocked.json()["code"] == "ACTIVE_TICKET_EXISTS"
