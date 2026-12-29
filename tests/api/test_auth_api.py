from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph
from app.api.service import AgentChatService
from app.core.clock import SystemClock
from app.main import create_app
from app.models import Operator
from app.security.passwords import hash_password
from app.security.principal import PrincipalAuthenticator, SignedPrincipalCodec
from app.services.auth import AuthService
from app.services.operations import AfterSalesOperationsService
from tests.unit.test_agent_graph import ScriptedModel

pytestmark = pytest.mark.usefixtures("seed_base")

SECRET = "auth-api-test-secret"
USER_EMAIL = "customer@example.com"
USER_PASSWORD = "ShopCareDemo123!"
OPERATOR_EMAIL = "agent@example.com"
OPERATOR_PASSWORD = "ShopCareAgent123!"


@contextmanager
def auth_api_client(service):
    authenticator = PrincipalAuthenticator(
        mode="signed",
        signing_secret=SECRET,
        local_tenant_id="demo",
    )
    auth_service = AuthService(
        service._session_factory,
        SystemClock(),
        SignedPrincipalCodec(SECRET),
        access_token_ttl_seconds=900,
        refresh_token_ttl_days=7,
        tenant_id="demo",
    )
    graph = build_graph(service, ScriptedModel(), checkpointer=InMemorySaver())
    app = create_app(
        chat_service=AgentChatService(graph),
        commerce_service=service,
        operations_service=AfterSalesOperationsService(
            service._session_factory,
            SystemClock(),
        ),
        auth_service=auth_service,
        principal_authenticator=authenticator,
        start_outbox_worker=False,
    )
    with TestClient(app) as client:
        yield client, auth_service


def configure_operator(session_factory, *, operator_id: str = "operator-1") -> None:
    with session_factory() as session:
        operator = session.get(Operator, operator_id)
        assert operator is not None
        operator.email = OPERATOR_EMAIL
        operator.password_hash = hash_password(OPERATOR_PASSWORD)
        session.commit()


def register_user(client: TestClient) -> dict:
    response = client.post(
        "/api/auth/register",
        json={
            "email": USER_EMAIL,
            "password": USER_PASSWORD,
            "display_name": "测试客户",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_register_login_me_refresh_and_logout_use_cookies_not_manual_tokens(
    service,
) -> None:
    with auth_api_client(service) as (client, _auth_service):
        registered = register_user(client)
        assert registered["principal"]["email"] == USER_EMAIL
        assert "password" not in str(registered).lower()
        assert client.cookies.get("shopcare_user_refresh")
        cookie = next(
            item
            for item in client.cookies.jar
            if item.name == "shopcare_user_refresh"
        )
        assert cookie.has_nonstandard_attr("HttpOnly")
        assert cookie.get_nonstandard_attr("SameSite").lower() == "lax"

        me = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {registered['access_token']}"},
        )
        old_refresh = client.cookies.get("shopcare_user_refresh")
        refreshed = client.post("/api/auth/refresh")
        new_refresh = client.cookies.get("shopcare_user_refresh")
        logout = client.post("/api/auth/logout")
        after_logout = client.post("/api/auth/refresh")

    assert me.status_code == 200
    assert me.json()["type"] == "USER"
    assert refreshed.status_code == 200
    assert new_refresh != old_refresh
    assert logout.status_code == 204
    assert after_logout.status_code == 401


def test_registration_rejects_duplicate_email_and_weak_password(service) -> None:
    with auth_api_client(service) as (client, _auth_service):
        register_user(client)
        duplicate = client.post(
            "/api/auth/register",
            json={
                "email": USER_EMAIL.upper(),
                "password": USER_PASSWORD,
                "display_name": "另一个用户",
            },
        )
        weak = client.post(
            "/api/auth/register",
            json={
                "email": "weak@example.com",
                "password": "short",
                "display_name": "弱密码",
            },
        )

    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "email_already_registered"
    assert weak.status_code == 422


def test_login_failures_use_a_generic_response_and_signed_mode_blocks_headers(
    service,
) -> None:
    with auth_api_client(service) as (client, _auth_service):
        register_user(client)
        client.post("/api/auth/logout")
        wrong_password = client.post(
            "/api/auth/login",
            json={"email": USER_EMAIL, "password": "WrongPassword123!"},
        )
        unknown_email = client.post(
            "/api/auth/login",
            json={"email": "unknown@example.com", "password": USER_PASSWORD},
        )
        spoofed = client.get("/api/returns", headers={"X-User-Id": "user-a"})

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json()["error"]["code"] == "invalid_credentials"
    assert unknown_email.json()["error"]["code"] == "invalid_credentials"
    assert spoofed.status_code == 401


def test_user_and_operator_tokens_are_kept_on_their_own_side(
    service, session_factory
) -> None:
    configure_operator(session_factory)
    with auth_api_client(service) as (client, _auth_service):
        user_token = register_user(client)["access_token"]
        operator_login = client.post(
            "/api/auth/operator/login",
            json={"email": OPERATOR_EMAIL, "password": OPERATOR_PASSWORD},
        )
        operator_token = operator_login.json()["access_token"]

        operator_me = client.get(
            "/api/auth/operator/me",
            headers={"Authorization": f"Bearer {operator_token}"},
        )
        user_orders = client.get(
            "/api/orders",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        user_cannot_call_ops = client.get(
            "/api/ops/returns",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        operator_cannot_call_user_api = client.get(
            "/api/returns",
            headers={"Authorization": f"Bearer {operator_token}"},
        )

    assert operator_login.status_code == 200
    assert operator_me.status_code == 200
    assert operator_me.json()["roles"] == ["AFTER_SALES_AGENT"]
    assert user_orders.status_code == 200
    assert user_cannot_call_ops.status_code == 401
    assert operator_cannot_call_user_api.status_code == 401


def test_inactive_operator_cannot_login(service, session_factory) -> None:
    configure_operator(session_factory)
    with session_factory() as session:
        operator = session.get(Operator, "operator-1")
        assert operator is not None
        operator.is_active = False
        session.commit()

    with auth_api_client(service) as (client, _auth_service):
        response = client.post(
            "/api/auth/operator/login",
            json={"email": OPERATOR_EMAIL, "password": OPERATOR_PASSWORD},
        )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_invalid_or_missing_signed_token_is_rejected(service) -> None:
    with auth_api_client(service) as (client, _auth_service):
        response = client.get("/api/auth/me")
        malformed = client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer not-a-token"},
        )

    assert response.status_code == 401
    assert malformed.status_code == 401
