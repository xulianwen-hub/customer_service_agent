import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph
from app.api.service import AgentChatService
from app.core.clock import FrozenClock
from app.main import create_app
from app.security.rate_limit import InMemoryRateLimiter
from tests.unit.test_agent_graph import ScriptedModel

pytestmark = pytest.mark.usefixtures("seed_base")


def test_metrics_and_request_correlation_id_are_exposed(
    service, session_factory
) -> None:
    graph = build_graph(service, ScriptedModel(), checkpointer=InMemorySaver())
    app = create_app(
        chat_service=AgentChatService(graph),
        commerce_service=service,
        start_outbox_worker=False,
    )
    with TestClient(app) as client:
        health = client.get("/health", headers={"X-Request-ID": "req-123"})
        metrics = client.get("/metrics")

    assert health.status_code == 200
    assert health.headers["X-Request-ID"] == "req-123"
    assert "shopcare_http_requests_total" in metrics.text
    assert 'path="/health"' in metrics.text
    assert "shopcare_return_tickets" in metrics.text
    assert "shopcare_outbox_events" in metrics.text
    assert "shopcare_handoff_requests" in metrics.text


def test_api_rate_limit_returns_429_with_retry_after(
    service, monkeypatch
) -> None:
    monkeypatch.setattr("app.api.dependencies.settings.user_rate_limit", 1)
    limiter = InMemoryRateLimiter(FrozenClock(service._clock.now()))
    graph = build_graph(service, ScriptedModel(), checkpointer=InMemorySaver())
    app = create_app(
        chat_service=AgentChatService(graph),
        commerce_service=service,
        rate_limiter=limiter,
        start_outbox_worker=False,
    )
    headers = {"X-User-Id": "user-a"}

    with TestClient(app) as client:
        first = client.get("/api/returns", headers=headers)
        second = client.get("/api/returns", headers=headers)

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.headers["Retry-After"] == "60"
    assert second.json()["error"]["code"] == "rate_limit_exceeded"
