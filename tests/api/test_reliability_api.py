from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph
from app.api.service import AgentChatService
from app.core.clock import FrozenClock
from app.main import create_app
from app.models import OutboxEvent
from app.services.reliability import OutboxRecoveryService
from tests.unit.test_agent_graph import ScriptedModel

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)

pytestmark = pytest.mark.usefixtures("seed_base")


def test_supervisor_can_requeue_a_dead_letter_through_the_api(
    service, session_factory
) -> None:
    with session_factory() as session:
        session.add(
            OutboxEvent(
                event_id="dead-event-1",
                aggregate_type="REFUND_ATTEMPT",
                aggregate_id="attempt-1",
                event_type="REFUND_REQUESTED",
                payload={"attempt_id": "attempt-1"},
                status="DEAD_LETTER",
                attempt_count=5,
                max_attempts=5,
                available_at=NOW,
                last_error="provider unavailable",
                requeue_count=0,
                version_id=2,
                created_at=NOW,
                updated_at=NOW,
                processed_at=NOW,
            )
        )
        session.commit()

    clock = FrozenClock(NOW)
    recovery = OutboxRecoveryService(session_factory, clock)
    graph = build_graph(service, ScriptedModel(), checkpointer=InMemorySaver())
    app = create_app(
        chat_service=AgentChatService(graph),
        commerce_service=service,
        outbox_recovery_service=recovery,
        start_outbox_worker=False,
    )

    with TestClient(app) as client:
        listed = client.get(
            "/api/ops/reliability/outbox?status=DEAD_LETTER",
            headers={"X-Operator-Id": "operator-1"},
        )
        forbidden = client.post(
            "/api/ops/reliability/outbox/dead-event-1/requeue",
            headers={"X-Operator-Id": "operator-1"},
        )
        requeued = client.post(
            "/api/ops/reliability/outbox/dead-event-1/requeue",
            headers={"X-Operator-Id": "supervisor-1"},
        )

    assert listed.status_code == 200
    assert listed.json()["events"][0]["event_id"] == "dead-event-1"
    assert forbidden.status_code == 403
    assert requeued.status_code == 200
    assert requeued.json()["status"] == "PENDING"
    assert requeued.json()["requeue_count"] == 1
    assert requeued.json()["last_requeued_by"] == "supervisor-1"
