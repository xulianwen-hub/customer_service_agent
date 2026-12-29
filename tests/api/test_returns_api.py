from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph
from app.api.service import AgentChatService
from app.main import create_app
from tests.unit.factories import add_active_ticket, add_order
from tests.unit.test_agent_graph import ScriptedModel

pytestmark = pytest.mark.usefixtures("seed_base")

HEADERS_A = {"X-User-Id": "user-a"}
HEADERS_B = {"X-User-Id": "user-b"}


@contextmanager
def return_api_client(service):
    graph = build_graph(service, ScriptedModel(), checkpointer=InMemorySaver())
    app = create_app(
        chat_service=AgentChatService(graph),
        commerce_service=service,
    )
    with TestClient(app) as client:
        yield client


def test_return_api_lists_and_returns_owned_tickets_only(
    service, session_factory
) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)

    with return_api_client(service) as client:
        own_list = client.get("/api/returns", headers=HEADERS_A)
        other_list = client.get("/api/returns", headers=HEADERS_B)
        own_detail = client.get(
            "/api/returns/NO-ticket-existing", headers=HEADERS_A
        )
        other_detail = client.get(
            "/api/returns/NO-ticket-existing", headers=HEADERS_B
        )

    assert own_list.status_code == 200
    assert own_list.json()["tickets"][0]["status"] == "PENDING_REVIEW"
    assert own_list.json()["tickets"][0]["status_label"] == "待审核"
    assert other_list.status_code == 200
    assert other_list.json() == {"tickets": []}
    assert own_detail.status_code == 200
    assert own_detail.json()["ticket_no"] == "NO-ticket-existing"
    assert own_detail.json()["can_cancel"] is True
    assert own_detail.json()["timeline"] == []
    assert other_detail.status_code == 404
    assert other_detail.json()["error"]["code"] == "return_not_found"


def test_return_api_requires_a_user_identity(service) -> None:
    with return_api_client(service) as client:
        response = client.get("/api/returns")

    assert response.status_code == 401


def test_create_return_is_idempotent_and_can_be_cancelled(
    service, session_factory
) -> None:
    item_id = add_order(session_factory, order_id="order-1", quantity=1)
    payload = {
        "order_id": "order-1",
        "order_item_id": item_id,
        "quantity": 1,
        "reason": "音质不符合预期",
    }
    headers = {"X-User-Id": "user-a", "Idempotency-Key": "return-create-1"}

    with return_api_client(service) as client:
        first = client.post("/api/returns", headers=headers, json=payload)
        second = client.post("/api/returns", headers=headers, json=payload)
        conflicting = client.post(
            "/api/returns",
            headers=headers,
            json={**payload, "reason": "包装破损"},
        )
        ticket_no = first.json()["ticket_no"]
        other_user = client.get(
            f"/api/returns/{ticket_no}",
            headers=HEADERS_B,
        )
        cancelled = client.post(
            f"/api/returns/{ticket_no}/cancel",
            headers=HEADERS_A,
        )
        cancelled_again = client.post(
            f"/api/returns/{ticket_no}/cancel",
            headers=HEADERS_A,
        )
        own_list = client.get("/api/returns", headers=HEADERS_A)

    assert first.status_code == 201
    assert first.json()["status"] == "PENDING_REVIEW"
    assert first.json()["can_cancel"] is True
    assert first.json()["timeline"][0]["status"] == "PENDING_REVIEW"
    assert second.status_code == 201
    assert second.json()["ticket_no"] == ticket_no
    assert conflicting.status_code == 409
    assert conflicting.json()["error"]["code"] == "idempotency_conflict"
    assert other_user.status_code == 404
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled_again.status_code == 200
    assert cancelled_again.json()["status"] == "CANCELLED"
    assert own_list.json()["tickets"][0]["status"] == "CANCELLED"


def test_create_return_rejects_ineligible_items_and_missing_idempotency_key(
    service, session_factory
) -> None:
    item_id = add_order(
        session_factory,
        order_id="order-expired",
        delivered_days_ago=12,
    )
    payload = {
        "order_id": "order-expired",
        "order_item_id": item_id,
        "quantity": 1,
        "reason": "商品不符合预期",
    }

    with return_api_client(service) as client:
        missing_key = client.post(
            "/api/returns",
            headers=HEADERS_A,
            json=payload,
        )
        rejected = client.post(
            "/api/returns",
            headers={**HEADERS_A, "Idempotency-Key": "expired-1"},
            json=payload,
        )

    assert missing_key.status_code == 422
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "after_sales_rejected"


def test_cancel_is_rejected_when_the_state_no_longer_allows_it(
    service, session_factory
) -> None:
    item_id = add_order(session_factory, order_id="order-1")
    add_active_ticket(
        session_factory,
        ticket_id="ticket-in-transit",
        order_id="order-1",
        order_item_id=item_id,
        status="IN_TRANSIT",
    )

    with return_api_client(service) as client:
        response = client.post(
            "/api/returns/NO-ticket-in-transit/cancel",
            headers=HEADERS_A,
        )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "return_cannot_be_cancelled"
