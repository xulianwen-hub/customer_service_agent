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
