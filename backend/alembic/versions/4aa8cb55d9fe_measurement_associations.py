"""Add explicit, auditable measurement to inspection associations."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "4aa8cb55d9fe"
down_revision: str | None = "6bf9ae153d10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "process_measurement_associations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("inspection_id", sa.String(length=36), nullable=False),
        sa.Column("measurement_id", sa.String(length=36), nullable=False),
        sa.Column("basis", sa.String(length=30), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("actor", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retracted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retracted_reason", sa.String(length=1000), nullable=True),
        sa.Column("retracted_by", sa.String(length=200), nullable=True),
        sa.CheckConstraint("basis = 'operator_asserted'", name="ck_measurement_link_basis"),
        sa.CheckConstraint("status IN ('active', 'retracted')", name="ck_measurement_link_status"),
        sa.ForeignKeyConstraint(["inspection_id"], ["inspections.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["measurement_id"], ["process_measurements.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "inspection_id",
            "measurement_id",
            name="uq_measurement_link_per_inspection",
        ),
    )
    op.create_index(
        "ix_measurement_link_tenant_inspection",
        "process_measurement_associations",
        ["tenant_id", "inspection_id"],
        unique=False,
    )
    op.create_index(
        "ix_process_measurement_associations_tenant_id",
        "process_measurement_associations",
        ["tenant_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_process_measurement_associations_tenant_id",
        table_name="process_measurement_associations",
    )
    op.drop_index(
        "ix_measurement_link_tenant_inspection", table_name="process_measurement_associations"
    )
    op.drop_table("process_measurement_associations")
