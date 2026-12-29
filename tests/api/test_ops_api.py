from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph
from app.api.service import AgentChatService
from app.integrations.local_adapters import LocalPaymentAdapter
from app.main import create_app
from app.models import Operator
from app.services.operations import AfterSalesOperationsService
from app.services.outbox import OutboxWorker
from tests.unit.factories import add_active_ticket, add_order
from tests.unit.test_agent_graph import ScriptedModel

pytestmark = pytest.mark.usefixtures("seed_base")

OPERATOR_HEADERS = {
    "X-Operator-Id": "operator-1",
    "Idempotency-Key": "operation-1",
}
TICKET_NO = "NO-ticket-existing"


@contextmanager
def ops_api_client(service, clock):
    operations = AfterSalesOperationsService(
        service._session_factory,
        clock,
    )
    worker = OutboxWorker(
        service._session_factory,
        LocalPaymentAdapter(),
        clock,
        worker_id="ops-test-worker",
    )
    graph = build_graph(service, ScriptedModel(), checkpointer=InMemorySaver())
    app = create_app(
        chat_service=AgentChatService(graph),
        commerce_service=service,
        operations_service=operations,
        outbox_worker=worker,
        start_outbox_worker=False,
    )
    with TestClient(app) as client:
        yield client, worker


def prepare_ticket(session_factory) -> None:
    add_order(session_factory)
    add_active_ticket(session_factory)


def test_ops_api_requires_a_known_active_operator(
    service, session_factory, clock
) -> None:
    prepare_ticket(session_factory)
    with ops_api_client(service, clock) as (client, _worker):
        missing = client.get("/api/ops/returns")
        unknown = client.get(
            "/api/ops/returns", headers={"X-Operator-Id": "missing"}
        )
        with session_factory() as session:
            operator = session.get(Operator, "operator-1")
            assert operator is not None
            operator.is_active = False
            session.commit()
        inactive = client.get(
            "/api/ops/returns", headers={"X-Operator-Id": "operator-1"}
        )

    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "authentication_required"
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "authentication_required"
    assert inactive.status_code == 403
    assert inactive.json()["error"]["code"] == "operator_permission_denied"


def test_ops_api_runs_the_complete_return_workflow(
    service, session_factory, clock
) -> None:
    prepare_ticket(session_factory)
    with ops_api_client(service, clock) as (client, worker):
        listed = client.get(
            "/api/ops/returns",
            headers={"X-Operator-Id": "operator-1"},
        )
        claimed = client.post(
            f"/api/ops/returns/{TICKET_NO}/claim",
            headers=OPERATOR_HEADERS,
        )
        approved = client.post(
            f"/api/ops/returns/{TICKET_NO}/approve",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "approve"},
            json={"notes": "符合退货条件"},
        )
        shipment = client.post(
            f"/api/ops/returns/{TICKET_NO}/shipment",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "shipment"},
            json={"carrier": "SF", "tracking_no": "SF123"},
        )
        received = client.post(
            f"/api/ops/returns/{TICKET_NO}/shipment/received",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "received"},
        )
        inspection_started = client.post(
            f"/api/ops/returns/{TICKET_NO}/inspection/start",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "inspection-start"},
        )
        inspection_completed = client.post(
            f"/api/ops/returns/{TICKET_NO}/inspection/complete",
            headers={
                **OPERATOR_HEADERS,
                "Idempotency-Key": "inspection-complete",
            },
            json={"result": "PASSED", "notes": "商品完好"},
        )
        refunded = client.post(
            f"/api/ops/returns/{TICKET_NO}/refund",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "refund"},
        )
        worker_delivery = worker.run_once()
        note = client.post(
            f"/api/ops/returns/{TICKET_NO}/notes",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "note"},
            json={"content": "已完成退款"},
        )
        detail = client.get(
            f"/api/ops/returns/{TICKET_NO}",
            headers={"X-Operator-Id": "operator-1"},
        )

    assert listed.status_code == 200
    assert listed.json()["tickets"][0]["ticket_no"] == TICKET_NO
    assert claimed.status_code == 200
    assert approved.json()["status"] == "APPROVED_AWAITING_SHIPMENT"
    assert shipment.json()["status"] == "IN_TRANSIT"
    assert received.json()["status"] == "RECEIVED"
    assert inspection_started.json()["status"] == "INSPECTING"
    assert inspection_completed.json()["status"] == "REFUNDING"
    assert refunded.json()["status"] == "REFUNDING"
    assert worker_delivery.delivered == 1
    assert note.json()["operation"] == "ADD_INTERNAL_NOTE"
    assert detail.status_code == 200
    body = detail.json()
    assert body["review"]["decision"] == "APPROVED"
    assert body["shipment"]["tracking_no"] == "SF123"
    assert body["inspection"]["result"] == "PASSED"
    assert body["refund"]["status"] == "SUCCEEDED"
    assert len(body["refund"]["attempts"]) == 1
    assert body["notes"][0]["content"] == "已完成退款"


def test_ops_api_maps_assignment_and_state_conflicts_to_409(
    service, session_factory, clock
) -> None:
    prepare_ticket(session_factory)
    with ops_api_client(service, clock) as (client, _worker):
        unassigned_approve = client.post(
            f"/api/ops/returns/{TICKET_NO}/approve",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "approve-too-early"},
            json={"notes": ""},
        )
        client.post(
            f"/api/ops/returns/{TICKET_NO}/claim",
            headers=OPERATOR_HEADERS,
        )
        client.post(
            f"/api/ops/returns/{TICKET_NO}/approve",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "approve"},
            json={"notes": ""},
        )
        repeated_with_new_key = client.post(
            f"/api/ops/returns/{TICKET_NO}/approve",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "approve-again"},
            json={"notes": ""},
        )

    assert unassigned_approve.status_code == 409
    assert (
        unassigned_approve.json()["error"]["code"]
        == "ticket_assignment_required"
    )
    assert repeated_with_new_key.status_code == 409
    assert (
        repeated_with_new_key.json()["error"]["code"]
        == "invalid_after_sales_transition"
    )


def test_ops_api_requires_idempotency_key_on_writes(
    service, session_factory, clock
) -> None:
    prepare_ticket(session_factory)
    with ops_api_client(service, clock) as (client, _worker):
        response = client.post(
            f"/api/ops/returns/{TICKET_NO}/claim",
            headers={"X-Operator-Id": "operator-1"},
        )

    assert response.status_code == 422


def test_failed_inspection_requires_api_notes(
    service, session_factory, clock
) -> None:
    prepare_ticket(session_factory)
    with ops_api_client(service, clock) as (client, _worker):
        response = client.post(
            f"/api/ops/returns/{TICKET_NO}/inspection/complete",
            headers={
                **OPERATOR_HEADERS,
                "Idempotency-Key": "inspection-failed",
            },
            json={"result": "FAILED", "notes": "  "},
        )

    assert response.status_code == 422


def test_rejection_notification_is_delivered_to_the_ticket_owner(
    service, session_factory, clock
) -> None:
    prepare_ticket(session_factory)
    with ops_api_client(service, clock) as (client, _worker):
        client.post(
            f"/api/ops/returns/{TICKET_NO}/claim",
            headers=OPERATOR_HEADERS,
        )
        rejected = client.post(
            f"/api/ops/returns/{TICKET_NO}/reject",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "reject"},
            json={"notes": "商品已超过退货期限"},
        )
        notifications = client.get(
            "/api/notifications",
            headers={"X-User-Id": "user-a"},
        )
        other_user = client.get(
            "/api/notifications",
            headers={"X-User-Id": "user-b"},
        )

    assert rejected.status_code == 200
    assert notifications.json()["unread_count"] == 1
    body = notifications.json()["notifications"][0]
    assert body["notification_type"] == "RETURN_REJECTED"
    assert body["title"] == "您的退货申请未通过审核"
    assert TICKET_NO in body["content"]
    assert "商品已超过退货期限" not in body["content"]
    assert other_user.json() == {"notifications": [], "unread_count": 0}


def test_approval_notification_is_delivered_to_the_user_and_marked_read(
    service, session_factory, clock
) -> None:
    prepare_ticket(session_factory)
    with ops_api_client(service, clock) as (client, _worker):
        client.post(
            f"/api/ops/returns/{TICKET_NO}/claim",
            headers=OPERATOR_HEADERS,
        )
        approved = client.post(
            f"/api/ops/returns/{TICKET_NO}/approve",
            headers={**OPERATOR_HEADERS, "Idempotency-Key": "approve"},
            json={"notes": "审核通过"},
        )
        notifications = client.get(
            "/api/notifications",
            headers={"X-User-Id": "user-a"},
        )
        other_user = client.get(
            "/api/notifications",
            headers={"X-User-Id": "user-b"},
        )
        notification_id = notifications.json()["notifications"][0][
            "notification_id"
        ]
        marked = client.post(
            f"/api/notifications/{notification_id}/read",
            headers={"X-User-Id": "user-a"},
        )
        after_read = client.get(
            "/api/notifications",
            headers={"X-User-Id": "user-a"},
        )
        all_notifications = client.get(
            "/api/notifications?unread_only=false",
            headers={"X-User-Id": "user-a"},
        )

    assert approved.status_code == 200
    assert notifications.status_code == 200
    assert notifications.json()["unread_count"] == 1
    body = notifications.json()["notifications"][0]
    assert body["title"] == "您的退货申请已经通过"
    assert TICKET_NO in body["content"]
    assert other_user.json() == {"notifications": [], "unread_count": 0}
    assert marked.status_code == 200
    assert marked.json()["read_at"] is not None
    assert after_read.json()["notifications"] == []
    assert after_read.json()["unread_count"] == 0
    assert all_notifications.status_code == 200
    assert all_notifications.json()["unread_count"] == 0
    assert all_notifications.json()["notifications"][0]["read_at"] is not None
