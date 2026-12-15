"""Add otp_configurations, otp_challenges, and otp_lockouts tables for Email OTP."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e9a4c2f7b1d0"
down_revision: str | None = "d7f3a1c8e2b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "otp_configurations",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("otp_expiry_seconds", sa.Integer(), nullable=False, server_default="300"),
        sa.Column("resend_cooldown_seconds", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("max_verification_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("lockout_duration_seconds", sa.Integer(), nullable=False, server_default="600"),
        sa.Column("auto_unlock_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_by", sa.String(length=200), nullable=False, server_default="system"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "otp_expiry_seconds >= 60 AND otp_expiry_seconds <= 1800",
            name="ck_otp_config_expiry_bounds",
        ),
        sa.CheckConstraint(
            "resend_cooldown_seconds >= 15 AND resend_cooldown_seconds <= 600",
            name="ck_otp_config_cooldown_bounds",
        ),
        sa.CheckConstraint(
            "max_verification_attempts >= 1 AND max_verification_attempts <= 10",
            name="ck_otp_config_attempts_bounds",
        ),
        sa.CheckConstraint(
            "lockout_duration_seconds >= 60 AND lockout_duration_seconds <= 604800",
            name="ck_otp_config_lockout_bounds",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "otp_challenges",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("keycloak_sub", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("roles_json", sa.Text(), nullable=False),
        sa.Column("login_scope", sa.String(length=20), nullable=False, server_default="workspace"),
        sa.Column("otp_salt", sa.String(length=64), nullable=False),
        sa.Column("otp_hash", sa.String(length=128), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("attempts_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resend_available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("login_scope IN ('workspace', 'admin')", name="ck_otp_login_scope"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_otp_challenges_email", "otp_challenges", ["email"], unique=False)
    op.create_index(
        "ix_otp_challenges_email_scope",
        "otp_challenges",
        ["email", "login_scope"],
        unique=False,
    )
    op.create_index(
        "ix_otp_challenges_keycloak_sub", "otp_challenges", ["keycloak_sub"], unique=False
    )
    op.create_index("ix_otp_challenges_tenant_id", "otp_challenges", ["tenant_id"], unique=False)

    op.create_table(
        "otp_lockouts",
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("keycloak_sub", sa.String(length=255), nullable=True),
        sa.Column("failed_attempts_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_failed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unlocked_by", sa.String(length=200), nullable=True),
        sa.Column("unlocked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("email"),
    )


def downgrade() -> None:
    op.drop_table("otp_lockouts")
    op.drop_index("ix_otp_challenges_tenant_id", table_name="otp_challenges")
    op.drop_index("ix_otp_challenges_keycloak_sub", table_name="otp_challenges")
    op.drop_index("ix_otp_challenges_email_scope", table_name="otp_challenges")
    op.drop_index("ix_otp_challenges_email", table_name="otp_challenges")
    op.drop_table("otp_challenges")
    op.drop_table("otp_configurations")
