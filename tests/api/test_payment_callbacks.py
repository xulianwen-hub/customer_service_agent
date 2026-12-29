import json

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select

from app.agent.graph import build_graph
from app.api.service import AgentChatService
from app.integrations.contracts import ExternalRefundStatus
from app.integrations.sandbox_adapters import SandboxPaymentAdapter
from app.main import create_app
from app.models import RefundAttempt
from app.services.outbox import OutboxWorker
from app.services.payment_callbacks import PaymentCallbackService
from tests.unit.test_agent_graph import ScriptedModel
from tests.unit.test_outbox_and_callbacks import MutableClock, prepare_refundable

pytestmark = pytest.mark.usefixtures("seed_base")


def callback_app(service, callback_service):
    graph = build_graph(service, ScriptedModel(), checkpointer=InMemorySaver())
    return create_app(
        chat_service=AgentChatService(graph),
        commerce_service=service,
        payment_callback_service=callback_service,
        start_outbox_worker=False,
    )


def test_signed_callback_updates_refund_and_duplicate_is_accepted(
    service, session_factory
) -> None:
    clock = MutableClock()
    operations, ticket_no = prepare_refundable(session_factory, clock)
    adapter = SandboxPaymentAdapter([ExternalRefundStatus.PROCESSING])
    worker = OutboxWorker(session_factory, adapter, clock, worker_id="worker-a")
    operations.create_refund(
        operator_id="operator-1",
        ticket_no=ticket_no,
        idempotency_key="refund-1",
    )
    worker.run_once()
    with session_factory() as session:
        attempt = session.scalar(select(RefundAttempt))
    assert attempt is not None
    assert attempt.provider_refund_id is not None

    callbacks = PaymentCallbackService(session_factory, clock, "callback-secret")
    body = json.dumps(
        {
            "event_id": "evt-1",
            "event_type": "refund.updated",
            "status": "SUCCEEDED",
            "idempotency_key": attempt.idempotency_key,
            "provider_refund_id": attempt.provider_refund_id,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-Payment-Signature": callbacks.signature_for(body),
    }

    with TestClient(callback_app(service, callbacks)) as client:
        first = client.post(
            "/api/integrations/payments/callback",
            content=body,
            headers=headers,
        )
        duplicate = client.post(
            "/api/integrations/payments/callback",
            content=body,
            headers=headers,
        )
        bad_signature = client.post(
            "/api/integrations/payments/callback",
            content=body,
            headers={"X-Payment-Signature": "sha256=invalid"},
        )

    assert first.status_code == 200
    assert first.json() == {
        "status": "accepted",
        "duplicate": False,
        "processing_status": "PROCESSED",
    }
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True
    assert bad_signature.status_code == 401
    assert bad_signature.json()["error"]["code"] == "invalid_callback_signature"


def test_callback_endpoint_is_explicitly_unavailable_without_a_secret(
    service,
) -> None:
    callbacks = PaymentCallbackService(service._session_factory, MutableClock(), "")
    with TestClient(callback_app(service, callbacks)) as client:
        response = client.post(
            "/api/integrations/payments/callback",
            content=b"{}",
            headers={"X-Payment-Signature": "sha256=unused"},
        )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "callback_not_configured"
