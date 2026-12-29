"""Add operator workbench data and idempotent command records.

Revision ID: 0003_after_sales_operations
Revises: 0002_after_sales_workflow
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_after_sales_operations"
down_revision: str | None = "0002_after_sales_workflow"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "operators",
        sa.Column("operator_id", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "role IN ('AFTER_SALES_AGENT', 'SUPERVISOR')",
            name="ck_operators_role",
        ),
        sa.PrimaryKeyConstraint("operator_id"),
    )

    with op.batch_alter_table("after_sales_tickets") as batch_op:
        batch_op.add_column(
            sa.Column("assigned_operator_id", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(sa.Column("assigned_at", sa.DateTime(), nullable=True))
        batch_op.create_foreign_key(
            "fk_after_sales_tickets_assigned_operator",
            "operators",
            ["assigned_operator_id"],
            ["operator_id"],
        )
    op.create_index(
        "ix_after_sales_ticket_assignment",
        "after_sales_tickets",
        ["assigned_operator_id", "status"],
        unique=False,
    )

    op.create_table(
        "after_sales_reviews",
        sa.Column("review_id", sa.String(length=64), nullable=False),
        sa.Column("ticket_id", sa.String(length=64), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("reviewer_id", sa.String(length=64), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "decision IN ('APPROVED', 'REJECTED')",
            name="ck_after_sales_reviews_decision",
        ),
        sa.ForeignKeyConstraint(["reviewer_id"], ["operators.operator_id"]),
        sa.ForeignKeyConstraint(["ticket_id"], ["after_sales_tickets.ticket_id"]),
        sa.PrimaryKeyConstraint("review_id"),
        sa.UniqueConstraint("ticket_id", name="uq_after_sales_reviews_ticket"),
    )

    op.create_table(
        "after_sales_notes",
        sa.Column("note_id", sa.String(length=64), nullable=False),
        sa.Column("ticket_id", sa.String(length=64), nullable=False),
        sa.Column("author_id", sa.String(length=64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["author_id"], ["operators.operator_id"]),
        sa.ForeignKeyConstraint(["ticket_id"], ["after_sales_tickets.ticket_id"]),
        sa.PrimaryKeyConstraint("note_id"),
    )
    op.create_index(
        "ix_after_sales_notes_ticket_time",
        "after_sales_notes",
        ["ticket_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "operator_command_records",
        sa.Column("command_id", sa.String(length=64), nullable=False),
        sa.Column("operator_id", sa.String(length=64), nullable=False),
        sa.Column("ticket_id", sa.String(length=64), nullable=False),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("response_payload", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('STARTED', 'COMPLETED')",
            name="ck_operator_commands_status",
        ),
        sa.ForeignKeyConstraint(["operator_id"], ["operators.operator_id"]),
        sa.ForeignKeyConstraint(["ticket_id"], ["after_sales_tickets.ticket_id"]),
        sa.PrimaryKeyConstraint("command_id"),
        sa.UniqueConstraint(
            "operator_id",
            "idempotency_key",
            name="uq_operator_commands_operator_key",
        ),
    )

    op.create_table(
        "refund_attempts",
        sa.Column("attempt_id", sa.String(length=64), nullable=False),
        sa.Column("refund_id", sa.String(length=64), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("provider_refund_id", sa.String(length=128), nullable=True),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.Column("failure_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('PROCESSING', 'SUCCEEDED', 'FAILED')",
            name="ck_refund_attempts_status",
        ),
        sa.CheckConstraint(
            "attempt_number > 0",
            name="ck_refund_attempts_number_positive",
        ),
        sa.ForeignKeyConstraint(["refund_id"], ["refund_records.refund_id"]),
        sa.PrimaryKeyConstraint("attempt_id"),
        sa.UniqueConstraint("idempotency_key", name="uq_refund_attempts_key"),
        sa.UniqueConstraint(
            "refund_id",
            "attempt_number",
            name="uq_refund_attempts_number",
        ),
    )


def downgrade() -> None:
    op.drop_table("refund_attempts")
    op.drop_table("operator_command_records")
    op.drop_index("ix_after_sales_notes_ticket_time", table_name="after_sales_notes")
    op.drop_table("after_sales_notes")
    op.drop_table("after_sales_reviews")
    op.drop_index(
        "ix_after_sales_ticket_assignment",
        table_name="after_sales_tickets",
    )
    with op.batch_alter_table("after_sales_tickets") as batch_op:
        batch_op.drop_constraint(
            "fk_after_sales_tickets_assigned_operator",
            type_="foreignkey",
        )
        batch_op.drop_column("assigned_at")
        batch_op.drop_column("assigned_operator_id")
    op.drop_table("operators")
