import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph
from app.api.service import AgentChatService
from app.core.clock import SystemClock
from app.main import create_app
from app.security.principal import (
    PrincipalAuthenticator,
    PrincipalType,
    SignedPrincipalCodec,
)
from app.services.operations import AfterSalesOperationsService
from tests.unit.test_agent_graph import ScriptedModel

pytestmark = pytest.mark.usefixtures("seed_base")


def signed_app(service):
    secret = "test-principal-secret"
    authenticator = PrincipalAuthenticator(
        mode="signed",
        signing_secret=secret,
    )
    graph = build_graph(service, ScriptedModel(), checkpointer=InMemorySaver())
    app = create_app(
        chat_service=AgentChatService(graph),
        commerce_service=service,
        operations_service=AfterSalesOperationsService(
            service._session_factory,
            SystemClock(),
        ),
        principal_authenticator=authenticator,
        start_outbox_worker=False,
    )
    return app, SignedPrincipalCodec(secret)


def test_signed_tokens_authenticate_user_and_operator_without_spoofable_headers(
    service,
) -> None:
    app, codec = signed_app(service)
    user_token = codec.issue(
        subject_id="user-a",
        principal_type=PrincipalType.USER,
        tenant_id="demo",
    )
    operator_token = codec.issue(
        subject_id="operator-1",
        principal_type=PrincipalType.OPERATOR,
        tenant_id="demo",
    )

    with TestClient(app) as client:
        signed_user = client.get(
            "/api/returns",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        spoofed_direct_header = client.get(
            "/api/returns",
            headers={"X-User-Id": "user-a"},
        )
        signed_operator = client.get(
            "/api/ops/returns",
            headers={"Authorization": f"Bearer {operator_token}"},
        )
        wrong_tenant_token = codec.issue(
            subject_id="user-a",
            principal_type=PrincipalType.USER,
            tenant_id="other-tenant",
        )
        wrong_tenant = client.get(
            "/api/returns",
            headers={"Authorization": f"Bearer {wrong_tenant_token}"},
        )

    assert signed_user.status_code == 200
    assert spoofed_direct_header.status_code == 401
    assert signed_operator.status_code == 200
    assert wrong_tenant.status_code == 401
