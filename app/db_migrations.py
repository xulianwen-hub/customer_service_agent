from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app.core.config import PROJECT_ROOT, normalize_database_url, settings

_BASELINE_TABLES = {
    "users",
    "products",
    "orders",
    "order_items",
    "logistics_events",
    "after_sales_tickets",
    "handoff_requests",
}
_M1_TABLES = {
    "after_sales_events",
    "return_shipments",
    "inspection_records",
    "refund_records",
}
_M1_TICKET_COLUMNS = {"approved_at", "cancelled_at", "completed_at"}
_M3_TABLES = {
    "operators",
    "after_sales_reviews",
    "after_sales_notes",
    "operator_command_records",
    "refund_attempts",
}
_M3_TICKET_COLUMNS = {"assigned_operator_id", "assigned_at"}
_M4_TABLES = {"outbox_events", "provider_callback_events"}
_M4_ATTEMPT_COLUMNS = {"command_id"}
_M5_TABLES = {"tenants"}
_M5_COLUMNS = {
    "users": {"tenant_id"},
    "operators": {"tenant_id"},
    "after_sales_tickets": {"tenant_id", "policy_version"},
}
_M6_TABLES = {"user_notifications"}
_M7_TABLES = {"auth_sessions"}
_M7_COLUMNS = {
    "users": {"email", "password_hash"},
    "operators": {"email", "password_hash"},
}


def make_alembic_config(database_url: str | None = None) -> Config:
    """Build an Alembic config that works regardless of the current directory."""
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    resolved_url = normalize_database_url(database_url or settings.database_url)
    config.set_main_option("sqlalchemy.url", resolved_url.replace("%", "%%"))
    return config


def upgrade_database(database_url: str | None = None) -> None:
    """Upgrade an empty, versioned, or pre-Alembic local database without reset."""
    url = normalize_database_url(database_url or settings.database_url)
    config = make_alembic_config(url)
    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        with engine.connect() as connection:
            current_revision = MigrationContext.configure(
                connection
            ).get_current_revision()
        business_tables = tables - {"alembic_version"}
        if current_revision is None and business_tables:
            ticket_columns = (
                {
                    column["name"]
                    for column in inspector.get_columns("after_sales_tickets")
                }
                if "after_sales_tickets" in tables
                else set()
            )
            attempt_columns = (
                {
                    column["name"]
                    for column in inspector.get_columns("refund_attempts")
                }
                if "refund_attempts" in tables
                else set()
            )
            m5_columns_present = all(
                required_columns
                <= {
                    column["name"]
                    for column in inspector.get_columns(table_name)
                }
                for table_name, required_columns in _M5_COLUMNS.items()
                if table_name in tables
            ) and all(
                table_name in tables for table_name in _M5_COLUMNS
            )
            m7_columns_present = all(
                required_columns
                <= {
                    column["name"]
                    for column in inspector.get_columns(table_name)
                }
                for table_name, required_columns in _M7_COLUMNS.items()
                if table_name in tables
            ) and all(
                table_name in tables for table_name in _M7_COLUMNS
            )
            m6_ready = (
                _M6_TABLES <= tables
                and _M5_TABLES <= tables
                and m5_columns_present
                and _M4_TABLES <= tables
                and _M4_ATTEMPT_COLUMNS <= attempt_columns
                and _M3_TICKET_COLUMNS <= ticket_columns
                and _M3_TABLES <= tables
                and _M1_TICKET_COLUMNS <= ticket_columns
                and _M1_TABLES <= tables
            )
            if m6_ready and _M7_TABLES <= tables and m7_columns_present:
                command.stamp(config, "head")
            elif m6_ready:
                command.stamp(config, "0006_user_notifications")
            elif (
                _M5_TABLES <= tables
                and m5_columns_present
                and _M4_TABLES <= tables
                and _M4_ATTEMPT_COLUMNS <= attempt_columns
                and _M3_TICKET_COLUMNS <= ticket_columns
                and _M3_TABLES <= tables
                and _M1_TICKET_COLUMNS <= ticket_columns
                and _M1_TABLES <= tables
            ):
                command.stamp(config, "0005_production_readiness")
            elif (
                _M4_TABLES <= tables
                and _M4_ATTEMPT_COLUMNS <= attempt_columns
                and _M3_TICKET_COLUMNS <= ticket_columns
                and _M3_TABLES <= tables
                and _M1_TICKET_COLUMNS <= ticket_columns
                and _M1_TABLES <= tables
            ):
                command.stamp(config, "0004_reliable_integrations")
            elif (
                _M3_TICKET_COLUMNS <= ticket_columns
                and _M3_TABLES <= tables
                and _M1_TICKET_COLUMNS <= ticket_columns
                and _M1_TABLES <= tables
            ):
                command.stamp(config, "0003_after_sales_operations")
            elif (
                _M1_TICKET_COLUMNS <= ticket_columns
                and _M1_TABLES <= tables
            ):
                command.stamp(config, "0002_after_sales_workflow")
            elif _BASELINE_TABLES <= tables:
                command.stamp(config, "0001_baseline")
            else:
                raise RuntimeError(
                    "Database schema is partial or unknown; refusing to guess "
                    "an Alembic revision"
                )
    finally:
        engine.dispose()

    command.upgrade(config, "head")


def database_revision(database_url: str) -> str | None:
    """Return the current revision for scripts and diagnostics."""
    from alembic.runtime.migration import MigrationContext
    from sqlalchemy import create_engine

    engine = create_engine(normalize_database_url(database_url))
    try:
        with engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()
