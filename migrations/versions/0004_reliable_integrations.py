"""Add the transactional outbox and provider callback inbox.

Revision ID: 0004_reliable_integrations
Revises: 0003_after_sales_operations
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_reliable_integrations"
down_revision: str | None = "0003_after_sales_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("refund_attempts") as batch_op:
        batch_op.add_column(sa.Column("command_id", sa.String(length=64), nullable=True))
        batch_op.create_foreign_key(
            "fk_refund_attempts_command",
            "operator_command_records",
            ["command_id"],
            ["command_id"],
        )

    op.create_table(
        "outbox_events",
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("aggregate_type", sa.String(length=64), nullable=False),
        sa.Column("aggregate_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(), nullable=False),
        sa.Column("lease_owner", sa.String(length=128), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("requeue_count", sa.Integer(), nullable=False),
        sa.Column("last_requeued_by", sa.String(length=64), nullable=True),
        sa.Column("version_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'SUCCEEDED', 'DEAD_LETTER')",
            name="ck_outbox_events_status",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="ck_outbox_attempt_count",
        ),
        sa.CheckConstraint(
            "requeue_count >= 0",
            name="ck_outbox_requeue_count",
        ),
        sa.CheckConstraint("max_attempts > 0", name="ck_outbox_max_attempts"),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        "ix_outbox_status_available",
        "outbox_events",
        ["status", "available_at"],
        unique=False,
    )

    op.create_table(
        "provider_callback_events",
        sa.Column("callback_id", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("external_event_id", sa.String(length=128), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("provider_refund_id", sa.String(length=128), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("processing_status", sa.String(length=32), nullable=False),
        sa.Column("processing_error", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "processing_status IN ('PROCESSED', 'IGNORED', 'FAILED')",
            name="ck_provider_callback_status",
        ),
        sa.PrimaryKeyConstraint("callback_id"),
        sa.UniqueConstraint(
            "provider",
            "external_event_id",
            name="uq_provider_callback_event",
        ),
    )


def downgrade() -> None:
    op.drop_table("provider_callback_events")
    op.drop_index("ix_outbox_status_available", table_name="outbox_events")
    op.drop_table("outbox_events")
    with op.batch_alter_table("refund_attempts") as batch_op:
        batch_op.drop_constraint("fk_refund_attempts_command", type_="foreignkey")
        batch_op.drop_column("command_id")
