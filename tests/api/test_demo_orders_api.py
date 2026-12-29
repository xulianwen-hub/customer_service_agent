from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import func, select

from app.agent.graph import build_graph
from app.api.service import AgentChatService
from app.core.config import settings
from app.main import create_app
from app.models import Order, Product
from tests.unit.test_agent_graph import ScriptedModel

pytestmark = pytest.mark.usefixtures("seed_base")

HEADERS = {"X-User-Id": "user-a"}


@contextmanager
def demo_api_client(service):
    graph = build_graph(service, ScriptedModel(), checkpointer=InMemorySaver())
    app = create_app(
        chat_service=AgentChatService(graph),
        commerce_service=service,
        start_outbox_worker=False,
    )
    with TestClient(app) as client:
        yield client


def test_demo_flag_controls_order_loading(
    service, session_factory, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "demo_mode", False)
    with demo_api_client(service) as client:
        disabled_config = client.get("/api/config")
        disabled = client.post("/api/demo/orders", headers=HEADERS)

    monkeypatch.setattr(settings, "demo_mode", True)
    with demo_api_client(service) as client:
        enabled_config = client.get("/api/config")
        created = client.post("/api/demo/orders", headers=HEADERS)
        repeated = client.post("/api/demo/orders", headers=HEADERS)
        listed = client.get("/api/orders", headers=HEADERS)
        unauthorized = client.post("/api/demo/orders")

    assert disabled_config.json() == {"demo_mode": False}
    assert disabled.status_code == 404
    assert disabled.json()["error"]["code"] == "demo_mode_disabled"
    assert enabled_config.json() == {"demo_mode": True}
    assert created.status_code == 200
    assert len(created.json()["orders"]) == 2
    assert repeated.status_code == 200
    assert repeated.json()["orders"] == created.json()["orders"]
    assert len(listed.json()["orders"]) == 2
    assert unauthorized.status_code == 401
    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(Order))
    assert count == 2


def test_demo_loading_reports_missing_product_catalog(
    service, session_factory, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "demo_mode", True)
    with session_factory() as session:
        for product in session.scalars(select(Product)):
            session.delete(product)
        session.commit()

    with demo_api_client(service) as client:
        response = client.post("/api/demo/orders", headers=HEADERS)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "demo_data_unavailable"
