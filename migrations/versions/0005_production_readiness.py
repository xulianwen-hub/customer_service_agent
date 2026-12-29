"""Add tenant boundaries and policy version snapshots.

Revision ID: 0005_production_readiness
Revises: 0004_reliable_integrations
Create Date: 2026-12-24
"""

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0005_production_readiness"
down_revision: str | None = "0004_reliable_integrations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id"),
    )
    tenant_table = sa.table(
        "tenants",
        sa.column("tenant_id", sa.String),
        sa.column("display_name", sa.String),
        sa.column("is_active", sa.Boolean),
        sa.column("created_at", sa.DateTime),
    )
    op.bulk_insert(
        tenant_table,
        [
            {
                "tenant_id": "demo",
                "display_name": "Demo tenant",
                "is_active": True,
                "created_at": datetime(2026, 1, 1),
            }
        ],
    )

    for table_name in ("users", "operators", "handoff_requests", "outbox_events"):
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.add_column(
                sa.Column(
                    "tenant_id",
                    sa.String(length=64),
                    server_default="demo",
                    nullable=False,
                )
            )
            batch_op.create_foreign_key(
                f"fk_{table_name}_tenant",
                "tenants",
                ["tenant_id"],
                ["tenant_id"],
            )
            batch_op.create_index(
                f"ix_{table_name}_tenant",
                ["tenant_id"],
                unique=False,
            )

    with op.batch_alter_table("after_sales_tickets") as batch_op:
        batch_op.add_column(
            sa.Column(
                "tenant_id",
                sa.String(length=64),
                server_default="demo",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "policy_version",
                sa.String(length=64),
                server_default="returns-2026.1",
                nullable=False,
            )
        )
        batch_op.create_foreign_key(
            "fk_after_sales_tickets_tenant",
            "tenants",
            ["tenant_id"],
            ["tenant_id"],
        )
        batch_op.create_index(
            "ix_after_sales_tickets_tenant_status",
            ["tenant_id", "status"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("after_sales_tickets") as batch_op:
        batch_op.drop_index("ix_after_sales_tickets_tenant_status")
        batch_op.drop_constraint("fk_after_sales_tickets_tenant", type_="foreignkey")
        batch_op.drop_column("policy_version")
        batch_op.drop_column("tenant_id")

    for table_name in reversed(("users", "operators", "handoff_requests", "outbox_events")):
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.drop_index(f"ix_{table_name}_tenant")
            batch_op.drop_constraint(f"fk_{table_name}_tenant", type_="foreignkey")
            batch_op.drop_column("tenant_id")

    op.drop_table("tenants")
