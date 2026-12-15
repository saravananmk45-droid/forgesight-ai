"""Add owner_user_id account isolation columns and unified OTP login scope."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f3b1d8c4a2e0"
down_revision: str | None = "e9a4c2f7b1d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OWNED_TABLES: tuple[str, ...] = (
    "datasets",
    "ai_models",
    "inspections",
    "workflow_executions",
    "process_fingerprints",
    "investigation_packets",
    "quality_forecasts",
    "adaptive_inspection_plans",
    "simulation_runs",
)


def upgrade() -> None:
    for table in _OWNED_TABLES:
        op.add_column(table, sa.Column("owner_user_id", sa.String(length=36), nullable=True))
        op.create_index(f"ix_{table}_owner_user_id", table, ["owner_user_id"], unique=False)

    with op.batch_alter_table("otp_challenges") as batch_op:
        batch_op.drop_constraint("ck_otp_login_scope", type_="check")
        batch_op.create_check_constraint(
            "ck_otp_login_scope", "login_scope IN ('workspace', 'admin', 'unified')"
        )


def downgrade() -> None:
    with op.batch_alter_table("otp_challenges") as batch_op:
        batch_op.drop_constraint("ck_otp_login_scope", type_="check")
        batch_op.create_check_constraint(
            "ck_otp_login_scope", "login_scope IN ('workspace', 'admin')"
        )

    for table in reversed(_OWNED_TABLES):
        op.drop_index(f"ix_{table}_owner_user_id", table_name=table)
        op.drop_column(table, "owner_user_id")
