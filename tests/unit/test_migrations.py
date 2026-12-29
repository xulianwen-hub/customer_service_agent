from pathlib import Path

from alembic import command
from sqlalchemy import create_engine, inspect, text

from app.db_migrations import database_revision, make_alembic_config, upgrade_database


def test_empty_database_upgrades_to_the_workflow_schema(tmp_path: Path) -> None:
    database = tmp_path / "migration.db"
    url = f"sqlite:///{database.as_posix()}"
    config = make_alembic_config(url)

    command.upgrade(config, "head")
    command.check(config)

    assert database_revision(url) == "0007_authentication"
    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        ticket_columns = {
            column["name"]
            for column in inspector.get_columns("after_sales_tickets")
        }
        user_columns = {
            column["name"] for column in inspector.get_columns("users")
        }
        operator_columns = {
            column["name"] for column in inspector.get_columns("operators")
        }
        auth_session_columns = {
            column["name"] for column in inspector.get_columns("auth_sessions")
        }
    finally:
        engine.dispose()

    assert {
        "after_sales_tickets",
        "after_sales_events",
        "return_shipments",
        "inspection_records",
        "refund_records",
        "operators",
        "after_sales_reviews",
        "after_sales_notes",
        "operator_command_records",
        "refund_attempts",
        "outbox_events",
        "provider_callback_events",
        "tenants",
        "user_notifications",
        "auth_sessions",
    } <= tables
    assert {
        "approved_at",
        "cancelled_at",
        "completed_at",
        "version_id",
        "assigned_operator_id",
        "assigned_at",
        "tenant_id",
        "policy_version",
    } <= ticket_columns
    assert {"email", "password_hash"} <= user_columns
    assert {"email", "password_hash"} <= operator_columns
    assert {
        "session_id",
        "principal_type",
        "subject_id",
        "tenant_id",
        "token_hash",
        "expires_at",
        "revoked_at",
        "created_at",
    } <= auth_session_columns
    engine = create_engine(url)
    try:
        attempt_columns = {
            column["name"]
            for column in inspect(engine).get_columns("refund_attempts")
        }
    finally:
        engine.dispose()
    assert "command_id" in attempt_columns


def test_m1_migration_can_be_downgraded_and_reapplied(tmp_path: Path) -> None:
    database = tmp_path / "roundtrip.db"
    url = f"sqlite:///{database.as_posix()}"
    config = make_alembic_config(url)

    command.upgrade(config, "head")
    command.downgrade(config, "0001_baseline")

    assert database_revision(url) == "0001_baseline"
    engine = create_engine(url)
    try:
        assert "refund_records" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()

    command.upgrade(config, "head")
    assert database_revision(url) == "0007_authentication"


def test_pre_auth_database_is_stamped_at_the_previous_revision(
    tmp_path: Path,
) -> None:
    database = tmp_path / "before-auth.db"
    url = f"sqlite:///{database.as_posix()}"
    config = make_alembic_config(url)
    command.upgrade(config, "0006_user_notifications")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (user_id, display_name, created_at, tenant_id) "
                    "VALUES ('kept-user', 'Kept user', '2026-01-01 00:00:00', 'demo')"
                )
            )
            connection.execute(text("DELETE FROM alembic_version"))
    finally:
        engine.dispose()

    upgrade_database(url)

    assert database_revision(url) == "0007_authentication"
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            display_name = connection.scalar(
                text("SELECT display_name FROM users WHERE user_id = 'kept-user'")
            )
    finally:
        engine.dispose()
    assert display_name == "Kept user"


def test_pre_alembic_database_is_stamped_then_upgraded_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "legacy.db"
    url = f"sqlite:///{database.as_posix()}"
    config = make_alembic_config(url)
    command.upgrade(config, "0001_baseline")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (user_id, display_name, created_at) "
                    "VALUES ('kept-user', 'Kept user', '2026-01-01 00:00:00')"
                )
            )
            connection.execute(text("DELETE FROM alembic_version"))
    finally:
        engine.dispose()

    upgrade_database(url)

    assert database_revision(url) == "0007_authentication"
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            display_name = connection.scalar(
                text("SELECT display_name FROM users WHERE user_id = 'kept-user'")
            )
    finally:
        engine.dispose()
    assert display_name == "Kept user"
