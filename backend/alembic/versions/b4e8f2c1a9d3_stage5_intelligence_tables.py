"""Stage 5 intelligence tables: quality_forecasts, adaptive_inspection_plans, simulation_runs."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b4e8f2c1a9d3"
down_revision: str | None = "9c2d1f8a4b7e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quality_forecasts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("asset_id", sa.String(length=36), nullable=False),
        sa.Column("product_code", sa.String(length=100), nullable=False),
        sa.Column("horizon_inspections", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("slope_per_inspection", sa.Float(), nullable=True),
        sa.Column("projected_score", sa.Float(), nullable=True),
        sa.Column("uncertainty_lower", sa.Float(), nullable=True),
        sa.Column("uncertainty_upper", sa.Float(), nullable=True),
        sa.Column("risk_band", sa.String(length=30), nullable=False, server_default="unknown"),
        sa.Column("summary_json", sa.Text(), nullable=False),
        sa.Column("epistemic_notice", sa.String(length=500), nullable=False),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('computed', 'insufficient_data')",
            name="ck_quality_forecast_status",
        ),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_quality_forecasts_tenant_id", "quality_forecasts", ["tenant_id"], unique=False
    )
    op.create_index(
        "ix_quality_forecasts_asset_id", "quality_forecasts", ["asset_id"], unique=False
    )

    op.create_table(
        "adaptive_inspection_plans",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("asset_id", sa.String(length=36), nullable=False),
        sa.Column("product_code", sa.String(length=100), nullable=False),
        sa.Column("mandatory_floor", sa.Float(), nullable=False, server_default="0.2"),
        sa.Column("recommended_rate", sa.Float(), nullable=False),
        sa.Column("rationale", sa.String(length=1000), nullable=False),
        sa.Column("evidence_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="proposed"),
        sa.Column("proposed_by", sa.String(length=200), nullable=False),
        sa.Column("approved_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('proposed', 'approved', 'rejected', 'retired')",
            name="ck_adaptive_plan_status",
        ),
        sa.CheckConstraint("mandatory_floor >= 0.1", name="ck_adaptive_plan_floor"),
        sa.CheckConstraint(
            "recommended_rate >= mandatory_floor AND recommended_rate <= 1.0",
            name="ck_adaptive_plan_rate_bounds",
        ),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_adaptive_plans_tenant_id", "adaptive_inspection_plans", ["tenant_id"], unique=False
    )
    op.create_index(
        "ix_adaptive_plans_asset_id", "adaptive_inspection_plans", ["asset_id"], unique=False
    )

    op.create_table(
        "simulation_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("asset_id", sa.String(length=36), nullable=False),
        sa.Column("product_code", sa.String(length=100), nullable=False),
        sa.Column("scenario_name", sa.String(length=200), nullable=False),
        sa.Column("inputs_json", sa.Text(), nullable=False),
        sa.Column("outputs_json", sa.Text(), nullable=False),
        sa.Column("uncertainty_notice", sa.String(length=500), nullable=False),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_simulation_runs_tenant_id", "simulation_runs", ["tenant_id"], unique=False)
    op.create_index("ix_simulation_runs_asset_id", "simulation_runs", ["asset_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_simulation_runs_asset_id", table_name="simulation_runs")
    op.drop_index("ix_simulation_runs_tenant_id", table_name="simulation_runs")
    op.drop_table("simulation_runs")

    op.drop_index("ix_adaptive_plans_asset_id", table_name="adaptive_inspection_plans")
    op.drop_index("ix_adaptive_plans_tenant_id", table_name="adaptive_inspection_plans")
    op.drop_table("adaptive_inspection_plans")

    op.drop_index("ix_quality_forecasts_asset_id", table_name="quality_forecasts")
    op.drop_index("ix_quality_forecasts_tenant_id", table_name="quality_forecasts")
    op.drop_table("quality_forecasts")
