"""PostgreSQL migration and API smoke coverage.

These tests run only when SHOPCARE_TEST_DATABASE_URL points at a disposable
PostgreSQL database whose name contains "test". The CI PostgreSQL job sets it.
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.agent.graph import build_graph
from app.api.service import AgentChatService
from app.core.clock import SystemClock
from app.db_migrations import database_revision, upgrade_database
from app.main import create_app
from app.security.principal import PrincipalAuthenticator, SignedPrincipalCodec
from app.services.auth import AuthService
from app.services.local_commerce import LocalCommerceService
from app.services.operations import AfterSalesOperationsService
from app.showcase_data import (
    DEMO_AGENT_EMAIL,
    DEMO_AGENT_PASSWORD,
    DEMO_CUSTOMER_PASSWORD,
    DEMO_USER_A_EMAIL,
    seed_showcase_data,
)
from tests.unit.test_agent_graph import ScriptedModel

TEST_DATABASE_URL = os.environ.get("SHOPCARE_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(
        not TEST_DATABASE_URL,
        reason="SHOPCARE_TEST_DATABASE_URL is not configured",
    ),
]

AUTH_SECRET = "postgres-integration-secret"


def database_url() -> str:
    assert TEST_DATABASE_URL is not None
    parsed = make_url(TEST_DATABASE_URL)
    if parsed.get_backend_name() != "postgresql":
        pytest.fail("SHOPCARE_TEST_DATABASE_URL must use PostgreSQL")
    if "test" not in (parsed.database or "").lower():
        pytest.fail("SHOPCARE_TEST_DATABASE_URL must point at a disposable test database")
    return TEST_DATABASE_URL


def reset_schema() -> None:
    engine = create_engine(database_url())
    try:
        with engine.begin() as connection:
            connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            connection.execute(text("CREATE SCHEMA public"))
    finally:
        engine.dispose()


def test_postgres_migrations_reach_head() -> None:
    url = database_url()
    reset_schema()

    upgrade_database(url)

    assert database_revision(url) == "0007_authentication"
    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        ticket_columns = {
            column["name"]
            for column in inspector.get_columns("after_sales_tickets")
        }
        auth_session_columns = {
            column["name"] for column in inspector.get_columns("auth_sessions")
        }
    finally:
        engine.dispose()

    assert {
        "users",
        "orders",
        "after_sales_tickets",
        "operators",
        "outbox_events",
        "user_notifications",
        "auth_sessions",
    } <= tables
    assert {"tenant_id", "policy_version"} <= ticket_columns
    assert {"principal_type", "token_hash", "expires_at"} <= auth_session_columns


def test_postgres_api_flow_uses_authentication_orders_returns_and_notifications() -> None:
    url = database_url()
    reset_schema()
    upgrade_database(url)

    engine = create_engine(url)
    session_factory = sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )
    try:
        seed_showcase_data(session_factory)
        commerce = LocalCommerceService(session_factory, SystemClock())
        operations = AfterSalesOperationsService(session_factory, SystemClock())
        graph = build_graph(
            commerce,
            ScriptedModel(),
            checkpointer=InMemorySaver(),
        )
        app = create_app(
            chat_service=AgentChatService(graph),
            commerce_service=commerce,
            operations_service=operations,
            auth_service=AuthService(
                session_factory,
                SystemClock(),
                SignedPrincipalCodec(AUTH_SECRET),
                access_token_ttl_seconds=900,
                refresh_token_ttl_days=7,
                tenant_id="demo",
            ),
            principal_authenticator=PrincipalAuthenticator(
                mode="signed",
                signing_secret=AUTH_SECRET,
                local_tenant_id="demo",
            ),
            start_outbox_worker=False,
        )

        with TestClient(app) as client:
            login = client.post(
                "/api/auth/login",
                json={
                    "email": DEMO_USER_A_EMAIL,
                    "password": DEMO_CUSTOMER_PASSWORD,
                },
            )
            assert login.status_code == 200
            user_headers = {
                "Authorization": f"Bearer {login.json()['access_token']}"
            }

            orders = client.get("/api/orders", headers=user_headers)
            assert orders.status_code == 200
            assert "202600002" in {
                order["order_id"] for order in orders.json()["orders"]
            }

            created = client.post(
                "/api/returns",
                headers={**user_headers, "Idempotency-Key": "postgres-return-1"},
                json={
                    "order_id": "202600002",
                    "order_item_id": "202600002-item-1",
                    "quantity": 1,
                    "reason": "音质不符合预期",
                },
            )
            assert created.status_code == 201
            ticket_no = created.json()["ticket_no"]

            operator_login = client.post(
                "/api/auth/operator/login",
                json={
                    "email": DEMO_AGENT_EMAIL,
                    "password": DEMO_AGENT_PASSWORD,
                },
            )
            assert operator_login.status_code == 200
            operator_headers = {
                "Authorization": f"Bearer {operator_login.json()['access_token']}"
            }
            claimed = client.post(
                f"/api/ops/returns/{ticket_no}/claim",
                headers={**operator_headers, "Idempotency-Key": "postgres-claim"},
            )
            approved = client.post(
                f"/api/ops/returns/{ticket_no}/approve",
                headers={**operator_headers, "Idempotency-Key": "postgres-approve"},
                json={"notes": "审核通过"},
            )
            notifications = client.get(
                "/api/notifications",
                headers=user_headers,
            )

        assert claimed.status_code == 200
        assert approved.status_code == 200
        assert approved.json()["status"] == "APPROVED_AWAITING_SHIPMENT"
        assert notifications.status_code == 200
        assert notifications.json()["unread_count"] == 1
        body = notifications.json()["notifications"][0]
        assert body["notification_type"] == "RETURN_APPROVED"
        assert body["title"] == "您的退货申请已经通过"
    finally:
        engine.dispose()
