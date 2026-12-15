"""Add v2.0 CameraStream, ZoneTerminal, MediaArtifact, GeminiAnalysis, AlertEvent, NotificationDelivery."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "f3b1d8c4a2e0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tenants",
        sa.Column("retention_days", sa.Integer(), nullable=False, server_default="365"),
    )
    op.add_column(
        "external_identities",
        sa.Column("plant_id", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "external_identities",
        sa.Column("zone_ids_json", sa.Text(), nullable=False, server_default="[]"),
    )
    with op.batch_alter_table("assets") as batch_op:
        batch_op.drop_constraint("ck_asset_type", type_="check")
        batch_op.create_check_constraint(
            "ck_asset_type",
            "asset_type IN ('plant', 'line', 'zone', 'workstation', 'machine')",
        )
        batch_op.add_column(sa.Column("manufacturing_stage", sa.String(length=40), nullable=True))

    op.add_column(
        "inspections",
        sa.Column("source_track", sa.String(length=32), nullable=False, server_default="manual_upload"),
    )
    op.add_column(
        "inspections",
        sa.Column("camera_stream_id", sa.String(length=36), nullable=True),
    )
    op.create_index("ix_inspections_camera_stream_id", "inspections", ["camera_stream_id"])

    op.add_column("audit_events", sa.Column("prev_hash", sa.String(length=64), nullable=True))
    op.add_column("audit_events", sa.Column("event_hash", sa.String(length=64), nullable=True))

    op.create_table(
        "camera_streams",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column(
            "machine_asset_id",
            sa.String(length=36),
            sa.ForeignKey("assets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("protocol", sa.String(length=30), nullable=False),
        sa.Column("stream_uri", sa.String(length=500), nullable=False),
        sa.Column("target_fps", sa.Float(), nullable=False),
        sa.Column("screening_threshold", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("last_frame_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "protocol IN ('rtsp', 'onvif', 'webcam', 'mp4_simulator')",
            name="ck_camera_stream_protocol",
        ),
        sa.CheckConstraint(
            "status IN ('live', 'degraded', 'offline', 'paused')",
            name="ck_camera_stream_status",
        ),
    )
    op.create_index("ix_camera_streams_tenant_id", "camera_streams", ["tenant_id"])
    op.create_index(
        "ix_camera_streams_tenant_machine",
        "camera_streams",
        ["tenant_id", "machine_asset_id"],
    )

    op.create_table(
        "zone_terminals",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column(
            "zone_asset_id",
            sa.String(length=36),
            sa.ForeignKey("assets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("terminal_code", sa.String(length=100), nullable=False),
        sa.Column("tts_voice", sa.String(length=80), nullable=False),
        sa.Column("tts_rate", sa.Float(), nullable=False),
        sa.Column("qe_emails_json", sa.Text(), nullable=False),
        sa.Column("maint_emails_json", sa.Text(), nullable=False),
        sa.Column("ws_connected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "terminal_code", name="uq_zone_terminal_code"),
    )
    op.create_index("ix_zone_terminals_tenant_id", "zone_terminals", ["tenant_id"])
    op.create_index("ix_zone_terminals_zone_asset_id", "zone_terminals", ["zone_asset_id"])

    op.create_table(
        "media_artifacts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column(
            "inspection_id",
            sa.String(length=36),
            sa.ForeignKey("inspections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("artifact_type", sa.String(length=40), nullable=False),
        sa.Column("storage_rel_path", sa.String(length=512), nullable=False),
        sa.Column("mime_type", sa.String(length=80), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("width_px", sa.Integer(), nullable=False),
        sa.Column("height_px", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("fps", sa.Float(), nullable=True),
        sa.Column("frame_timestamp_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "artifact_type IN ('raw_image', 'raw_video', 'keyframe', 'annotated_frame', 'event_clip')",
            name="ck_media_artifact_type",
        ),
    )
    op.create_index("ix_media_artifacts_inspection", "media_artifacts", ["inspection_id"])
    op.create_index("ix_media_artifacts_sha256", "media_artifacts", ["sha256"])

    op.create_table(
        "gemini_analyses",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column(
            "inspection_id",
            sa.String(length=36),
            sa.ForeignKey("inspections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("gemini_model", sa.String(length=80), nullable=False),
        sa.Column("prompt_version", sa.String(length=40), nullable=False),
        sa.Column("schema_version", sa.String(length=40), nullable=False),
        sa.Column("defect_category", sa.String(length=60), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("visual_citations_json", sa.Text(), nullable=False),
        sa.Column("advisory_hypotheses_json", sa.Text(), nullable=False),
        sa.Column("containment_actions_json", sa.Text(), nullable=False),
        sa.Column("visual_evidence_summary", sa.Text(), nullable=False),
        sa.Column("raw_response_sha256", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "severity IN ('INFO', 'WARNING', 'CRITICAL_STOP')",
            name="ck_gemini_severity",
        ),
        sa.CheckConstraint(
            "status IN ('completed', 'fallback_human_review')",
            name="ck_gemini_status",
        ),
    )
    op.create_index("ix_gemini_inspection", "gemini_analyses", ["inspection_id"])

    op.create_table(
        "alert_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column(
            "zone_asset_id",
            sa.String(length=36),
            sa.ForeignKey("assets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "machine_asset_id",
            sa.String(length=36),
            sa.ForeignKey("assets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "inspection_id",
            sa.String(length=36),
            sa.ForeignKey("inspections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "gemini_analysis_id",
            sa.String(length=36),
            sa.ForeignKey("gemini_analyses.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("defect_category", sa.String(length=60), nullable=False),
        sa.Column("dedup_key", sa.String(length=200), nullable=False),
        sa.Column(
            "deduplicated_parent_id",
            sa.String(length=36),
            sa.ForeignKey("alert_events.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_by", sa.String(length=200), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("machine_stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ack_note", sa.String(length=500), nullable=True),
        sa.Column("resolved_by", sa.String(length=200), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_note", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            "severity IN ('INFO', 'WARNING', 'CRITICAL_STOP')",
            name="ck_alert_event_severity",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'acknowledged', 'escalated', 'resolved')",
            name="ck_alert_event_status",
        ),
    )
    op.create_index(
        "ix_alert_events_tenant_status",
        "alert_events",
        ["tenant_id", "status", "detected_at"],
    )

    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column(
            "alert_event_id",
            sa.String(length=36),
            sa.ForeignKey("alert_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("recipient", sa.String(length=254), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "channel IN ('email', 'ws_hmi', 'tts_pa')",
            name="ck_notification_channel",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'retried', 'deduplicated')",
            name="ck_notification_delivery_status",
        ),
    )
    op.create_index(
        "ix_notification_deliveries_alert",
        "notification_deliveries",
        ["alert_event_id"],
    )


def downgrade() -> None:
    op.drop_table("notification_deliveries")
    op.drop_table("alert_events")
    op.drop_table("gemini_analyses")
    op.drop_table("media_artifacts")
    op.drop_table("zone_terminals")
    op.drop_table("camera_streams")
    op.drop_column("audit_events", "event_hash")
    op.drop_column("audit_events", "prev_hash")
    op.drop_index("ix_inspections_camera_stream_id", table_name="inspections")
    op.drop_column("inspections", "camera_stream_id")
    op.drop_column("inspections", "source_track")
    with op.batch_alter_table("assets") as batch_op:
        batch_op.drop_column("manufacturing_stage")
        batch_op.drop_constraint("ck_asset_type", type_="check")
        batch_op.create_check_constraint(
            "ck_asset_type", "asset_type IN ('plant', 'line', 'workstation', 'machine')"
        )
    op.drop_column("external_identities", "zone_ids_json")
    op.drop_column("external_identities", "plant_id")
    op.drop_column("tenants", "retention_days")
