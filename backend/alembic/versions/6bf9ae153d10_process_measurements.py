"""Add source-preserving process measurements."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "6bf9ae153d10"
down_revision: str | None = "255a9c7d8285"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "process_measurements",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("asset_id", sa.String(length=36), nullable=False),
        sa.Column("source_system", sa.String(length=100), nullable=False),
        sa.Column("source_id", sa.String(length=200), nullable=False),
        sa.Column("parameter", sa.String(length=100), nullable=False),
        sa.Column("value_raw", sa.String(length=64), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("observed_at_raw", sa.String(length=40), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quality_flag", sa.String(length=20), nullable=False),
        sa.Column(
            "arrival_status", sa.String(length=20), nullable=False, server_default="in_order"
        ),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id", "asset_id", "source_system", "source_id", "parameter",
            name="uq_measurement_source_parameter_per_asset",
        ),
    )
    op.create_index(
        "ix_measurement_tenant_asset_observed",
        "process_measurements",
        ["tenant_id", "asset_id", "observed_at"],
        unique=False,
    )
    op.create_index(
        "ix_process_measurements_tenant_id", "process_measurements", ["tenant_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_process_measurements_tenant_id", table_name="process_measurements")
    op.drop_index("ix_measurement_tenant_asset_observed", table_name="process_measurements")
    op.drop_table("process_measurements")
