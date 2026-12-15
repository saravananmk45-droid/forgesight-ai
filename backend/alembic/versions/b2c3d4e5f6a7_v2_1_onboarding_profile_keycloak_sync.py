"""Add v2.1 user_accounts profile onboarding and Keycloak sync columns."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b2c3d4e5f6a7"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("user_accounts") as batch_op:
        batch_op.add_column(sa.Column("employee_id", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("phone_number", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("department", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("designation", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("plant_id", sa.String(length=100), nullable=True))
        batch_op.add_column(
            sa.Column("zone_ids_json", sa.Text(), nullable=False, server_default="[]")
        )
        batch_op.add_column(sa.Column("shift", sa.String(length=40), nullable=True))
        batch_op.add_column(
            sa.Column("profile_completed", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(sa.Column("keycloak_user_id", sa.String(length=255), nullable=True))
        batch_op.add_column(
            sa.Column("keycloak_sync_status", sa.String(length=30), nullable=False, server_default="pending")
        )


def downgrade() -> None:
    with op.batch_alter_table("user_accounts") as batch_op:
        batch_op.drop_column("keycloak_sync_status")
        batch_op.drop_column("keycloak_user_id")
        batch_op.drop_column("profile_completed")
        batch_op.drop_column("shift")
        batch_op.drop_column("zone_ids_json")
        batch_op.drop_column("plant_id")
        batch_op.drop_column("designation")
        batch_op.drop_column("department")
        batch_op.drop_column("phone_number")
        batch_op.drop_column("employee_id")
