"""Persist revoked operator sessions for immediate logout."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "8f04c2a1d6b9"
down_revision: str | None = "4aa8cb55d9fe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "revoked_sessions",
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("session_id"),
    )
    op.create_index(
        "ix_revoked_sessions_expires", "revoked_sessions", ["expires_at"], unique=False
    )
    op.create_index(
        "ix_revoked_sessions_tenant_id", "revoked_sessions", ["tenant_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_revoked_sessions_tenant_id", table_name="revoked_sessions")
    op.drop_index("ix_revoked_sessions_expires", table_name="revoked_sessions")
    op.drop_table("revoked_sessions")
