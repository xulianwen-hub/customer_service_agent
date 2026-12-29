"""Add the auditable return workflow foundation.

Revision ID: 0002_after_sales_workflow
Revises: 0001_baseline
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_after_sales_workflow"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("after_sales_tickets") as batch_op:
        batch_op.add_column(sa.Column("approved_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("cancelled_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("completed_at", sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "version_id",
                sa.Integer(),
                server_default=sa.text("1"),
                nullable=False,
            )
        )

    op.create_table(
        "after_sales_events",
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("ticket_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("actor_type", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=128), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "actor_type IN ('USER', 'OPERATOR', 'SYSTEM')",
            name="ck_after_sales_events_actor_type",
        ),
        sa.ForeignKeyConstraint(["ticket_id"], ["after_sales_tickets.ticket_id"]),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        "ix_after_sales_events_ticket_time",
        "after_sales_events",
        ["ticket_id", "occurred_at"],
        unique=False,
    )

    op.create_table(
        "return_shipments",
        sa.Column("shipment_id", sa.String(length=64), nullable=False),
        sa.Column("ticket_id", sa.String(length=64), nullable=False),
        sa.Column("carrier", sa.String(length=100), nullable=False),
        sa.Column("tracking_no", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("shipped_at", sa.DateTime(), nullable=True),
        sa.Column("received_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('CREATED', 'IN_TRANSIT', 'RECEIVED', 'EXCEPTION', 'CANCELLED')",
            name="ck_return_shipments_status",
        ),
        sa.ForeignKeyConstraint(["ticket_id"], ["after_sales_tickets.ticket_id"]),
        sa.PrimaryKeyConstraint("shipment_id"),
        sa.UniqueConstraint("carrier", "tracking_no", name="uq_return_shipments_tracking"),
        sa.UniqueConstraint("idempotency_key"),
        sa.UniqueConstraint("ticket_id", name="uq_return_shipments_ticket"),
    )

    op.create_table(
        "inspection_records",
        sa.Column("inspection_id", sa.String(length=64), nullable=False),
        sa.Column("ticket_id", sa.String(length=64), nullable=False),
        sa.Column("result", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("inspector_id", sa.String(length=128), nullable=False),
        sa.Column("inspected_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "result IN ('PASSED', 'FAILED')",
            name="ck_inspection_records_result",
        ),
        sa.ForeignKeyConstraint(["ticket_id"], ["after_sales_tickets.ticket_id"]),
        sa.PrimaryKeyConstraint("inspection_id"),
        sa.UniqueConstraint("ticket_id", name="uq_inspection_records_ticket"),
    )

    op.create_table(
        "refund_records",
        sa.Column("refund_id", sa.String(length=64), nullable=False),
        sa.Column("ticket_id", sa.String(length=64), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("provider_refund_id", sa.String(length=128), nullable=True),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.Column("failure_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("amount_cents > 0", name="ck_refund_records_amount"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'SUCCEEDED', 'FAILED')",
            name="ck_refund_records_status",
        ),
        sa.ForeignKeyConstraint(["ticket_id"], ["after_sales_tickets.ticket_id"]),
        sa.PrimaryKeyConstraint("refund_id"),
        sa.UniqueConstraint("idempotency_key"),
        sa.UniqueConstraint("provider_refund_id"),
        sa.UniqueConstraint("ticket_id", name="uq_refund_records_ticket"),
    )


def downgrade() -> None:
    op.drop_table("refund_records")
    op.drop_table("inspection_records")
    op.drop_table("return_shipments")
    op.drop_index(
        "ix_after_sales_events_ticket_time", table_name="after_sales_events"
    )
    op.drop_table("after_sales_events")
    with op.batch_alter_table("after_sales_tickets") as batch_op:
        batch_op.drop_column("version_id")
        batch_op.drop_column("completed_at")
        batch_op.drop_column("cancelled_at")
        batch_op.drop_column("approved_at")
