"""Stage 1 foundation schema: tenancy, hierarchy, RBAC, manufacturing, lineage, workflows."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "9c2d1f8a4b7e"
down_revision: str | None = "8f04c2a1d6b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('active', 'suspended', 'archived')", name="ck_tenant_status"
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "roles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.create_table(
        "permissions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.String(length=36), nullable=False),
        sa.Column("permission_id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("role_id", "permission_id"),
    )

    op.create_table(
        "user_accounts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'disabled', 'locked')", name="ck_user_status"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "email", name="uq_user_tenant_email"),
        sa.UniqueConstraint("tenant_id", "username", name="uq_user_tenant_username"),
    )
    op.create_index("ix_user_accounts_tenant_id", "user_accounts", ["tenant_id"], unique=False)

    with op.batch_alter_table("assets") as batch_op:
        batch_op.add_column(sa.Column("parent_id", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column(
                "lifecycle_status",
                sa.String(length=30),
                nullable=False,
                server_default="active",
            )
        )
        batch_op.create_foreign_key(
            "fk_assets_parent_id", "assets", ["parent_id"], ["id"], ondelete="RESTRICT"
        )
        batch_op.create_index("ix_assets_parent_id", ["parent_id"], unique=False)
        batch_op.create_check_constraint(
            "ck_asset_type",
            "asset_type IN ('plant', 'line', 'workstation', 'machine')",
        )
        batch_op.create_check_constraint(
            "ck_asset_lifecycle_status",
            "lifecycle_status IN ('active', 'inactive', 'retired')",
        )

    op.create_table(
        "user_role_assignments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("role_id", sa.String(length=36), nullable=False),
        sa.Column("scope_asset_id", sa.String(length=36), nullable=True),
        sa.Column("assigned_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["scope_asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["user_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id", "user_id", "role_id", "scope_asset_id", name="uq_user_role_scope"
        ),
    )
    op.create_index(
        "ix_user_role_assignments_tenant_id", "user_role_assignments", ["tenant_id"], unique=False
    )
    op.create_index(
        "ix_user_role_assignments_user_id", "user_role_assignments", ["user_id"], unique=False
    )

    op.create_table(
        "products",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("product_code", sa.String(length=100), nullable=False),
        sa.Column("variant_code", sa.String(length=100), nullable=False),
        sa.Column("revision", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'retired')", name="ck_product_status"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id", "product_code", "variant_code", "revision", name="uq_product_variant_rev"
        ),
    )
    op.create_index("ix_products_tenant_id", "products", ["tenant_id"], unique=False)

    op.create_table(
        "components",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("product_id", sa.String(length=36), nullable=False),
        sa.Column("component_code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("revision", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'retired')", name="ck_component_status"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id", "product_id", "component_code", "revision", name="uq_component_rev"
        ),
    )
    op.create_index("ix_components_product_id", "components", ["product_id"], unique=False)
    op.create_index("ix_components_tenant_id", "components", ["tenant_id"], unique=False)

    op.create_table(
        "production_batches",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("asset_id", sa.String(length=36), nullable=False),
        sa.Column("product_id", sa.String(length=36), nullable=True),
        sa.Column("batch_code", sa.String(length=100), nullable=False),
        sa.Column("source_system", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="open"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('open', 'completed', 'on_hold', 'closed')",
            name="ck_production_batch_status",
        ),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "batch_code", name="uq_batch_tenant_code"),
    )
    op.create_index(
        "ix_production_batches_asset_id", "production_batches", ["asset_id"], unique=False
    )
    op.create_index(
        "ix_production_batches_tenant_id", "production_batches", ["tenant_id"], unique=False
    )

    op.create_table(
        "maintenance_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("asset_id", sa.String(length=36), nullable=False),
        sa.Column("source_system", sa.String(length=100), nullable=False),
        sa.Column("source_id", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("summary", sa.String(length=1000), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id", "asset_id", "source_system", "source_id", name="uq_maintenance_source"
        ),
    )
    op.create_index(
        "ix_maintenance_records_asset_id", "maintenance_records", ["asset_id"], unique=False
    )
    op.create_index(
        "ix_maintenance_records_tenant_id", "maintenance_records", ["tenant_id"], unique=False
    )

    op.create_table(
        "datasets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("domain_stage", sa.String(length=60), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=False),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_dataset_tenant_name"),
    )
    op.create_index("ix_datasets_tenant_id", "datasets", ["tenant_id"], unique=False)

    op.create_table(
        "dataset_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("dataset_id", sa.String(length=36), nullable=False),
        sa.Column("version", sa.String(length=80), nullable=False),
        sa.Column("source_url", sa.String(length=500), nullable=False),
        sa.Column("license_id", sa.String(length=200), nullable=False),
        sa.Column("rights_reference", sa.String(length=500), nullable=False),
        sa.Column("rights_reviewed", sa.Boolean(), nullable=False),
        sa.Column("acquisition_date", sa.String(length=20), nullable=False),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("manifest_path", sa.String(length=500), nullable=False),
        sa.Column("image_count", sa.Integer(), nullable=False),
        sa.Column("normal_count", sa.Integer(), nullable=False),
        sa.Column("anomaly_count", sa.Integer(), nullable=False),
        sa.Column("split_counts_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="validated"),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'validated', 'approved', 'retired')",
            name="ck_dataset_version_status",
        ),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "dataset_id", "version", name="uq_dataset_version"),
    )
    op.create_index(
        "ix_dataset_versions_dataset_id", "dataset_versions", ["dataset_id"], unique=False
    )
    op.create_index(
        "ix_dataset_versions_tenant_id", "dataset_versions", ["tenant_id"], unique=False
    )

    op.create_table(
        "ai_models",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("task_type", sa.String(length=60), nullable=False),
        sa.Column("asset_id", sa.String(length=36), nullable=True),
        sa.Column("product_code", sa.String(length=100), nullable=True),
        sa.Column("description", sa.String(length=1000), nullable=False),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_ai_model_tenant_name"),
    )
    op.create_index("ix_ai_models_tenant_id", "ai_models", ["tenant_id"], unique=False)

    op.create_table(
        "model_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("ai_model_id", sa.String(length=36), nullable=False),
        sa.Column("dataset_version_id", sa.String(length=36), nullable=True),
        sa.Column("version", sa.String(length=80), nullable=False),
        sa.Column("artifact_path", sa.String(length=500), nullable=False),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=False),
        sa.Column("preprocessing_version", sa.String(length=100), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("metrics_json", sa.Text(), nullable=False),
        sa.Column("intended_use", sa.String(length=500), nullable=False),
        sa.Column("limitations", sa.String(length=1000), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="draft"),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'evaluated', 'approved', 'deployed', 'retired', 'rejected')",
            name="ck_model_version_status",
        ),
        sa.ForeignKeyConstraint(["ai_model_id"], ["ai_models.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"], ["dataset_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "ai_model_id", "version", name="uq_ai_model_version"),
    )
    op.create_index(
        "ix_model_versions_ai_model_id", "model_versions", ["ai_model_id"], unique=False
    )
    op.create_index("ix_model_versions_tenant_id", "model_versions", ["tenant_id"], unique=False)

    with op.batch_alter_table("predictions") as batch_op:
        batch_op.add_column(sa.Column("model_version_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("artifact_sha256", sa.String(length=64), nullable=True))
        batch_op.add_column(
            sa.Column("dataset_manifest_sha256", sa.String(length=64), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_predictions_model_version_id",
            "model_versions",
            ["model_version_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_table(
        "workflows",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("entity_type", sa.String(length=60), nullable=False),
        sa.Column("escalation_minutes", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_workflow_tenant_name"),
    )
    op.create_index("ix_workflows_tenant_id", "workflows", ["tenant_id"], unique=False)

    op.create_table(
        "workflow_executions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("workflow_id", sa.String(length=36), nullable=True),
        sa.Column("target_type", sa.String(length=60), nullable=False),
        sa.Column("target_id", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=250), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="open"),
        sa.Column("priority", sa.String(length=30), nullable=False, server_default="medium"),
        sa.Column("assignee_user_id", sa.String(length=36), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'assigned', 'investigating', 'pending_approval', "
            "'escalated', 'closed', 'rejected')",
            name="ck_workflow_exec_status",
        ),
        sa.ForeignKeyConstraint(["assignee_user_id"], ["user_accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["workflow_id"], ["workflows.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_workflow_exec_tenant_status",
        "workflow_executions",
        ["tenant_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_workflow_executions_tenant_id", "workflow_executions", ["tenant_id"], unique=False
    )

    op.create_table(
        "approvals",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=60), nullable=False),
        sa.Column("target_id", sa.String(length=100), nullable=False),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=False),
        sa.Column("scope_summary", sa.String(length=300), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("requested_by", sa.String(length=200), nullable=False),
        sa.Column("approver_actor", sa.String(length=200), nullable=True),
        sa.Column("decision", sa.String(length=30), nullable=False, server_default="pending"),
        sa.Column("decision_reason", sa.String(length=1000), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "decision IN ('pending', 'approved', 'rejected', 'invalidated')",
            name="ck_approval_decision",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_approval_tenant_target",
        "approvals",
        ["tenant_id", "target_type", "target_id"],
        unique=False,
    )
    op.create_index("ix_approvals_tenant_id", "approvals", ["tenant_id"], unique=False)

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("recipient_user_id", sa.String(length=36), nullable=True),
        sa.Column("channel", sa.String(length=40), nullable=False),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("target_id", sa.String(length=100), nullable=False),
        sa.Column("message", sa.String(length=1000), nullable=False),
        sa.Column(
            "delivery_status", sa.String(length=30), nullable=False, server_default="pending"
        ),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "delivery_status IN ('pending', 'delivered', 'failed', 'acknowledged')",
            name="ck_notification_delivery_status",
        ),
        sa.ForeignKeyConstraint(["recipient_user_id"], ["user_accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_tenant_id", "notifications", ["tenant_id"], unique=False)

    op.create_table(
        "process_fingerprints",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("asset_id", sa.String(length=36), nullable=False),
        sa.Column("product_code", sa.String(length=100), nullable=False),
        sa.Column("version", sa.String(length=60), nullable=False),
        sa.Column("envelope_json", sa.Text(), nullable=False),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="draft"),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'retired')", name="ck_fingerprint_status"
        ),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id", "asset_id", "product_code", "version", name="uq_fingerprint_scope_ver"
        ),
    )
    op.create_index(
        "ix_process_fingerprints_tenant_id", "process_fingerprints", ["tenant_id"], unique=False
    )

    op.create_table(
        "investigation_packets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("inspection_id", sa.String(length=36), nullable=False),
        sa.Column("summary_json", sa.Text(), nullable=False),
        sa.Column("candidate_factors_json", sa.Text(), nullable=False),
        sa.Column("epistemic_notice", sa.String(length=500), nullable=False),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["inspection_id"], ["inspections.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_investigation_packets_inspection_id",
        "investigation_packets",
        ["inspection_id"],
        unique=False,
    )
    op.create_index(
        "ix_investigation_packets_tenant_id",
        "investigation_packets",
        ["tenant_id"],
        unique=False,
    )

    op.create_table(
        "quality_memory_entries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("inspection_id", sa.String(length=36), nullable=False),
        sa.Column("review_id", sa.String(length=36), nullable=False),
        sa.Column("defect_category", sa.String(length=100), nullable=False),
        sa.Column(
            "adjudication_status", sa.String(length=30), nullable=False, server_default="pending"
        ),
        sa.Column("adjudicated_by", sa.String(length=200), nullable=True),
        sa.Column("promoted_dataset_version_id", sa.String(length=36), nullable=True),
        sa.Column("notes", sa.String(length=1000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "adjudication_status IN ('pending', 'adjudicated', 'promoted', 'rejected')",
            name="ck_quality_memory_status",
        ),
        sa.ForeignKeyConstraint(["inspection_id"], ["inspections.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["promoted_dataset_version_id"], ["dataset_versions.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["review_id"], ["reviews.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_quality_memory_entries_inspection_id",
        "quality_memory_entries",
        ["inspection_id"],
        unique=False,
    )
    op.create_index(
        "ix_quality_memory_entries_tenant_id",
        "quality_memory_entries",
        ["tenant_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_quality_memory_entries_tenant_id", table_name="quality_memory_entries")
    op.drop_index("ix_quality_memory_entries_inspection_id", table_name="quality_memory_entries")
    op.drop_table("quality_memory_entries")

    op.drop_index("ix_investigation_packets_tenant_id", table_name="investigation_packets")
    op.drop_index("ix_investigation_packets_inspection_id", table_name="investigation_packets")
    op.drop_table("investigation_packets")

    op.drop_index("ix_process_fingerprints_tenant_id", table_name="process_fingerprints")
    op.drop_table("process_fingerprints")

    op.drop_index("ix_notifications_tenant_id", table_name="notifications")
    op.drop_table("notifications")

    op.drop_index("ix_approvals_tenant_id", table_name="approvals")
    op.drop_index("ix_approval_tenant_target", table_name="approvals")
    op.drop_table("approvals")

    op.drop_index("ix_workflow_executions_tenant_id", table_name="workflow_executions")
    op.drop_index("ix_workflow_exec_tenant_status", table_name="workflow_executions")
    op.drop_table("workflow_executions")

    op.drop_index("ix_workflows_tenant_id", table_name="workflows")
    op.drop_table("workflows")

    with op.batch_alter_table("predictions") as batch_op:
        batch_op.drop_constraint("fk_predictions_model_version_id", type_="foreignkey")
        batch_op.drop_column("dataset_manifest_sha256")
        batch_op.drop_column("artifact_sha256")
        batch_op.drop_column("model_version_id")

    op.drop_index("ix_model_versions_tenant_id", table_name="model_versions")
    op.drop_index("ix_model_versions_ai_model_id", table_name="model_versions")
    op.drop_table("model_versions")

    op.drop_index("ix_ai_models_tenant_id", table_name="ai_models")
    op.drop_table("ai_models")

    op.drop_index("ix_dataset_versions_tenant_id", table_name="dataset_versions")
    op.drop_index("ix_dataset_versions_dataset_id", table_name="dataset_versions")
    op.drop_table("dataset_versions")

    op.drop_index("ix_datasets_tenant_id", table_name="datasets")
    op.drop_table("datasets")

    op.drop_index("ix_maintenance_records_tenant_id", table_name="maintenance_records")
    op.drop_index("ix_maintenance_records_asset_id", table_name="maintenance_records")
    op.drop_table("maintenance_records")

    op.drop_index("ix_production_batches_tenant_id", table_name="production_batches")
    op.drop_index("ix_production_batches_asset_id", table_name="production_batches")
    op.drop_table("production_batches")

    op.drop_index("ix_components_tenant_id", table_name="components")
    op.drop_index("ix_components_product_id", table_name="components")
    op.drop_table("components")

    op.drop_index("ix_products_tenant_id", table_name="products")
    op.drop_table("products")

    op.drop_index("ix_user_role_assignments_user_id", table_name="user_role_assignments")
    op.drop_index("ix_user_role_assignments_tenant_id", table_name="user_role_assignments")
    op.drop_table("user_role_assignments")

    with op.batch_alter_table("assets") as batch_op:
        batch_op.drop_constraint("ck_asset_lifecycle_status", type_="check")
        batch_op.drop_constraint("ck_asset_type", type_="check")
        batch_op.drop_index("ix_assets_parent_id")
        batch_op.drop_constraint("fk_assets_parent_id", type_="foreignkey")
        batch_op.drop_column("lifecycle_status")
        batch_op.drop_column("parent_id")

    op.drop_index("ix_user_accounts_tenant_id", table_name="user_accounts")
    op.drop_table("user_accounts")
    op.drop_table("role_permissions")
    op.drop_table("permissions")
    op.drop_table("roles")
    op.drop_table("tenants")
