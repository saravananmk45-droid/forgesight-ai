"""Relational domain models for ForgeSight AI; media bytes live outside SQL."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from forgesight.db import Base


def now_utc() -> datetime:
    return datetime.now(UTC)


class Tenant(Base):
    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'suspended', 'archived')", name="ck_tenant_status"),
    )

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=365)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    role_permissions: Mapped[list["RolePermission"]] = relationship(
        back_populates="role", cascade="all, delete-orphan"
    )


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    code: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(String(300), nullable=False)


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[str] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_id: Mapped[str] = mapped_column(
        ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True
    )

    role: Mapped[Role] = relationship(back_populates="role_permissions")
    permission: Mapped[Permission] = relationship()


class UserAccount(Base):
    __tablename__ = "user_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "username", name="uq_user_tenant_username"),
        UniqueConstraint("tenant_id", "email", name="uq_user_tenant_email"),
        CheckConstraint("status IN ('active', 'disabled', 'locked')", name="ck_user_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    username: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")
    employee_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    designation: Mapped[str | None] = mapped_column(String(120), nullable=True)
    plant_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    zone_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    shift: Mapped[str | None] = mapped_column(String(40), nullable=True)
    profile_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    keycloak_user_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    keycloak_sync_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False
    )


    role_assignments: Mapped[list["UserRoleAssignment"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    external_identities: Mapped[list["ExternalIdentity"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class ExternalIdentity(Base):
    """Links verified Keycloak/OIDC subjects cleanly to internal tenant-scoped user accounts."""

    __tablename__ = "external_identities"
    __table_args__ = (
        UniqueConstraint("issuer", "subject", name="uq_external_identity_issuer_sub"),
        Index("ix_external_identities_tenant_user", "tenant_id", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False, default="keycloak")
    issuer: Mapped[str] = mapped_column(String(300), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    email_at_link: Mapped[str] = mapped_column(String(255), nullable=False)
    plant_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    zone_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    last_authenticated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    user: Mapped[UserAccount] = relationship(back_populates="external_identities")


class UserRoleAssignment(Base):
    __tablename__ = "user_role_assignments"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "user_id",
            "role_id",
            "scope_asset_id",
            name="uq_user_role_scope",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role_id: Mapped[str] = mapped_column(
        ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False
    )
    scope_asset_id: Mapped[str | None] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=True
    )
    assigned_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    user: Mapped[UserAccount] = relationship(back_populates="role_assignments")
    role: Mapped[Role] = relationship()


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "external_id", name="uq_asset_tenant_external"),
        CheckConstraint(
            "asset_type IN ('plant', 'line', 'zone', 'workstation', 'machine')",
            name="ck_asset_type",
        ),
        CheckConstraint(
            "lifecycle_status IN ('active', 'inactive', 'retired')",
            name="ck_asset_lifecycle_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    external_id: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(40), nullable=False, default="workstation")
    manufacturing_stage: Mapped[str | None] = mapped_column(String(40), nullable=True)
    lifecycle_status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    parent: Mapped["Asset | None"] = relationship(
        remote_side=[id], back_populates="children"
    )
    children: Mapped[list["Asset"]] = relationship(
        back_populates="parent", passive_deletes="all"
    )
    inspections: Mapped[list["Inspection"]] = relationship(
        back_populates="asset", passive_deletes="all"
    )
    measurements: Mapped[list["ProcessMeasurement"]] = relationship(
        back_populates="asset", passive_deletes="all"
    )
    maintenance_records: Mapped[list["MaintenanceRecord"]] = relationship(
        back_populates="asset", passive_deletes="all"
    )


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "product_code", "variant_code", "revision", name="uq_product_variant_rev"
        ),
        CheckConstraint("status IN ('active', 'retired')", name="ck_product_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    variant_code: Mapped[str] = mapped_column(String(100), nullable=False, default="default")
    revision: Mapped[str] = mapped_column(String(40), nullable=False, default="1.0")
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    components: Mapped[list["Component"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )


class Component(Base):
    __tablename__ = "components"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "product_id", "component_code", "revision", name="uq_component_rev"
        ),
        CheckConstraint("status IN ('active', 'retired')", name="ck_component_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    product_id: Mapped[str] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    component_code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    revision: Mapped[str] = mapped_column(String(40), nullable=False, default="1.0")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    product: Mapped[Product] = relationship(back_populates="components")


class ProductionBatch(Base):
    __tablename__ = "production_batches"
    __table_args__ = (
        UniqueConstraint("tenant_id", "batch_code", name="uq_batch_tenant_code"),
        CheckConstraint(
            "status IN ('open', 'completed', 'on_hold', 'closed')",
            name="ck_production_batch_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    product_id: Mapped[str | None] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=True
    )
    batch_code: Mapped[str] = mapped_column(String(100), nullable=False)
    source_system: Mapped[str] = mapped_column(String(100), nullable=False, default="manual")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="open")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "asset_id", "source_system", "source_id", name="uq_maintenance_source"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_system: Mapped[str] = mapped_column(String(100), nullable=False)
    source_id: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    summary: Mapped[str] = mapped_column(String(1000), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    asset: Mapped[Asset] = relationship(back_populates="maintenance_records")


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_dataset_tenant_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    domain_stage: Mapped[str] = mapped_column(String(60), nullable=False, default="benchmark")
    description: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    versions: Mapped[list["DatasetVersion"]] = relationship(back_populates="dataset")


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "dataset_id", "version", name="uq_dataset_version"),
        CheckConstraint(
            "status IN ('draft', 'validated', 'approved', 'retired')",
            name="ck_dataset_version_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    source_url: Mapped[str] = mapped_column(String(500), nullable=False)
    license_id: Mapped[str] = mapped_column(String(200), nullable=False)
    rights_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    rights_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    acquisition_date: Mapped[str] = mapped_column(String(20), nullable=False)
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_path: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    image_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    normal_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    anomaly_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    split_counts_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="validated")
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    dataset: Mapped[Dataset] = relationship(back_populates="versions")


class AIModel(Base):
    __tablename__ = "ai_models"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_ai_model_tenant_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    task_type: Mapped[str] = mapped_column(String(60), nullable=False, default="anomaly")
    asset_id: Mapped[str | None] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=True
    )
    product_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    versions: Mapped[list["ModelVersion"]] = relationship(back_populates="ai_model")


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "ai_model_id", "version", name="uq_ai_model_version"),
        CheckConstraint(
            "status IN ('draft', 'evaluated', 'approved', 'deployed', 'retired', 'rejected')",
            name="ck_model_version_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    ai_model_id: Mapped[str] = mapped_column(
        ForeignKey("ai_models.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    dataset_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=True
    )
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    artifact_path: Mapped[str] = mapped_column(String(500), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    preprocessing_version: Mapped[str] = mapped_column(
        String(100), nullable=False, default="grayscale-64x64-v1"
    )
    threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.35)
    metrics_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    intended_use: Mapped[str] = mapped_column(String(500), nullable=False)
    limitations: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="draft")
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    ai_model: Mapped[AIModel] = relationship(back_populates="versions")


class ProcessMeasurement(Base):
    """Immutable source observation; engineering interpretation is deliberately separate."""

    __tablename__ = "process_measurements"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "asset_id",
            "source_system",
            "source_id",
            "parameter",
            name="uq_measurement_source_parameter_per_asset",
        ),
        Index("ix_measurement_tenant_asset_observed", "tenant_id", "asset_id", "observed_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    )
    source_system: Mapped[str] = mapped_column(String(100), nullable=False)
    source_id: Mapped[str] = mapped_column(String(200), nullable=False)
    parameter: Mapped[str] = mapped_column(String(100), nullable=False)
    value_raw: Mapped[str] = mapped_column(String(64), nullable=False)
    unit: Mapped[str] = mapped_column(String(40), nullable=False)
    observed_at_raw: Mapped[str] = mapped_column(String(40), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    quality_flag: Mapped[str] = mapped_column(String(20), nullable=False)
    arrival_status: Mapped[str] = mapped_column(String(20), nullable=False, default="in_order")
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    asset: Mapped[Asset] = relationship(back_populates="measurements")
    associations: Mapped[list["ProcessMeasurementAssociation"]] = relationship(
        back_populates="measurement"
    )


class ProcessMeasurementAssociation(Base):
    """Auditable operator assertion linking a source reading to an inspection."""

    __tablename__ = "process_measurement_associations"
    __table_args__ = (
        CheckConstraint("basis = 'operator_asserted'", name="ck_measurement_link_basis"),
        CheckConstraint("status IN ('active', 'retracted')", name="ck_measurement_link_status"),
        UniqueConstraint(
            "tenant_id",
            "inspection_id",
            "measurement_id",
            name="uq_measurement_link_per_inspection",
        ),
        Index("ix_measurement_link_tenant_inspection", "tenant_id", "inspection_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    inspection_id: Mapped[str] = mapped_column(
        ForeignKey("inspections.id", ondelete="RESTRICT"), nullable=False
    )
    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("process_measurements.id", ondelete="RESTRICT"), nullable=False
    )
    basis: Mapped[str] = mapped_column(String(30), nullable=False, default="operator_asserted")
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    actor: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    retracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retracted_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    retracted_by: Mapped[str | None] = mapped_column(String(200), nullable=True)

    inspection: Mapped["Inspection"] = relationship(back_populates="measurement_associations")
    measurement: Mapped[ProcessMeasurement] = relationship(back_populates="associations")


class Inspection(Base):
    __tablename__ = "inspections"
    __table_args__ = (
        Index("ix_inspection_tenant_created", "tenant_id", "created_at"),
        UniqueConstraint(
            "tenant_id", "asset_id", "source_id", name="uq_inspection_source_per_asset"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    )
    source_track: Mapped[str] = mapped_column(
        String(32), nullable=False, default="manual_upload"
    )
    camera_stream_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    source_id: Mapped[str] = mapped_column(String(200), nullable=False)
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    batch_id: Mapped[str] = mapped_column(String(100), nullable=False)
    image_key: Mapped[str] = mapped_column(String(500), nullable=False)
    image_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    image_width: Mapped[int] = mapped_column(Integer, nullable=False)
    image_height: Mapped[int] = mapped_column(Integer, nullable=False)
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="not_evaluated")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    asset: Mapped[Asset] = relationship(back_populates="inspections")
    prediction: Mapped["Prediction | None"] = relationship(
        back_populates="inspection", uselist=False
    )
    reviews: Mapped[list["Review"]] = relationship(back_populates="inspection")
    measurement_associations: Mapped[list[ProcessMeasurementAssociation]] = relationship(
        back_populates="inspection"
    )


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    inspection_id: Mapped[str] = mapped_column(
        ForeignKey("inspections.id", ondelete="CASCADE"), unique=True
    )
    model_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True
    )
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    artifact_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dataset_manifest_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    score: Mapped[float | None] = mapped_column(nullable=True)
    threshold: Mapped[float | None] = mapped_column(nullable=True)
    evidence_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    inspection: Mapped[Inspection] = relationship(back_populates="prediction")


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    inspection_id: Mapped[str] = mapped_column(
        ForeignKey("inspections.id", ondelete="RESTRICT"), nullable=False
    )
    disposition: Mapped[str] = mapped_column(String(40), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    reviewer: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    inspection: Mapped[Inspection] = relationship(back_populates="reviews")


class Workflow(Base):
    __tablename__ = "workflows"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_workflow_tenant_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    escalation_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class WorkflowExecution(Base):
    __tablename__ = "workflow_executions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'assigned', 'investigating', 'pending_approval', "
            "'escalated', 'closed', 'rejected')",
            name="ck_workflow_exec_status",
        ),
        Index("ix_workflow_exec_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    workflow_id: Mapped[str | None] = mapped_column(
        ForeignKey("workflows.id", ondelete="SET NULL"), nullable=True
    )
    target_type: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="open")
    priority: Mapped[str] = mapped_column(String(30), nullable=False, default="medium")
    assignee_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="SET NULL"), nullable=True
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('pending', 'approved', 'rejected', 'invalidated')",
            name="ck_approval_decision",
        ),
        Index("ix_approval_tenant_target", "tenant_id", "target_type", "target_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    target_type: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    scope_summary: Mapped[str] = mapped_column(String(300), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(200), nullable=False)
    approver_actor: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decision: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    decision_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "delivery_status IN ('pending', 'delivered', 'failed', 'acknowledged')",
            name="ck_notification_delivery_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    recipient_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="SET NULL"), nullable=True
    )
    channel: Mapped[str] = mapped_column(String(40), nullable=False, default="in_app")
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProcessFingerprint(Base):
    __tablename__ = "process_fingerprints"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "asset_id", "product_code", "version", name="uq_fingerprint_scope_ver"
        ),
        CheckConstraint("status IN ('draft', 'approved', 'retired')", name="ck_fingerprint_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    )
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str] = mapped_column(String(60), nullable=False)
    envelope_json: Mapped[str] = mapped_column(Text, nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="draft")
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class InvestigationPacket(Base):
    __tablename__ = "investigation_packets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    inspection_id: Mapped[str] = mapped_column(
        ForeignKey("inspections.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    summary_json: Mapped[str] = mapped_column(Text, nullable=False)
    candidate_factors_json: Mapped[str] = mapped_column(Text, nullable=False)
    epistemic_notice: Mapped[str] = mapped_column(String(500), nullable=False)
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class QualityMemoryEntry(Base):
    __tablename__ = "quality_memory_entries"
    __table_args__ = (
        CheckConstraint(
            "adjudication_status IN ('pending', 'adjudicated', 'promoted', 'rejected')",
            name="ck_quality_memory_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    inspection_id: Mapped[str] = mapped_column(
        ForeignKey("inspections.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    review_id: Mapped[str] = mapped_column(
        ForeignKey("reviews.id", ondelete="RESTRICT"), nullable=False
    )
    defect_category: Mapped[str] = mapped_column(String(100), nullable=False)
    adjudication_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending"
    )
    adjudicated_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    promoted_dataset_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class QualityForecast(Base):
    __tablename__ = "quality_forecasts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('computed', 'insufficient_data')",
            name="ck_quality_forecast_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    horizon_inspections: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    slope_per_inspection: Mapped[float | None] = mapped_column(Float, nullable=True)
    projected_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    uncertainty_lower: Mapped[float | None] = mapped_column(Float, nullable=True)
    uncertainty_upper: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_band: Mapped[str] = mapped_column(String(30), nullable=False, default="unknown")
    summary_json: Mapped[str] = mapped_column(Text, nullable=False)
    epistemic_notice: Mapped[str] = mapped_column(String(500), nullable=False)
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class AdaptiveInspectionPlan(Base):
    __tablename__ = "adaptive_inspection_plans"
    __table_args__ = (
        CheckConstraint(
            "status IN ('proposed', 'approved', 'rejected', 'retired')",
            name="ck_adaptive_plan_status",
        ),
        CheckConstraint("mandatory_floor >= 0.1", name="ck_adaptive_plan_floor"),
        CheckConstraint(
            "recommended_rate >= mandatory_floor AND recommended_rate <= 1.0",
            name="ck_adaptive_plan_rate_bounds",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    mandatory_floor: Mapped[float] = mapped_column(Float, nullable=False, default=0.2)
    recommended_rate: Mapped[float] = mapped_column(Float, nullable=False)
    rationale: Mapped[str] = mapped_column(String(1000), nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="proposed")
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    proposed_by: Mapped[str] = mapped_column(String(200), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SimulationRun(Base):
    __tablename__ = "simulation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    scenario_name: Mapped[str] = mapped_column(String(200), nullable=False)
    inputs_json: Mapped[str] = mapped_column(Text, nullable=False)
    outputs_json: Mapped[str] = mapped_column(Text, nullable=False)
    uncertainty_notice: Mapped[str] = mapped_column(String(500), nullable=False)
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(200), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class RevokedSession(Base):
    """Persisted logout marker for a signed local operator session."""

    __tablename__ = "revoked_sessions"
    __table_args__ = (Index("ix_revoked_sessions_expires", "expires_at"),)

    session_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class OtpConfiguration(Base):
    """Dynamic Super Admin configuration for Email OTP expiry, cooldown, attempts, and lockout."""

    __tablename__ = "otp_configurations"
    __table_args__ = (
        CheckConstraint(
            "otp_expiry_seconds >= 60 AND otp_expiry_seconds <= 1800",
            name="ck_otp_config_expiry_bounds",
        ),
        CheckConstraint(
            "resend_cooldown_seconds >= 15 AND resend_cooldown_seconds <= 600",
            name="ck_otp_config_cooldown_bounds",
        ),
        CheckConstraint(
            "max_verification_attempts >= 1 AND max_verification_attempts <= 10",
            name="ck_otp_config_attempts_bounds",
        ),
        CheckConstraint(
            "lockout_duration_seconds >= 60 AND lockout_duration_seconds <= 604800",
            name="ck_otp_config_lockout_bounds",
        ),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default="default")
    otp_expiry_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    resend_cooldown_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    max_verification_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    lockout_duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=600)
    auto_unlock_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[str] = mapped_column(String(200), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False
    )


class OtpChallenge(Base):
    """Salted HMAC-SHA256 Email OTP challenge bound to verified Keycloak user & login scope."""

    __tablename__ = "otp_challenges"
    __table_args__ = (
        CheckConstraint(
            "login_scope IN ('workspace', 'admin', 'unified')", name="ck_otp_login_scope"
        ),
        Index("ix_otp_challenges_email_scope", "email", "login_scope"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    keycloak_sub: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(100), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    roles_json: Mapped[str] = mapped_column(Text, nullable=False)
    login_scope: Mapped[str] = mapped_column(String(20), nullable=False, default="workspace")
    otp_salt: Mapped[str] = mapped_column(String(64), nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    attempts_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resend_available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class OtpLockout(Base):
    """Per-account OTP lockout state enforced on backend with automatic expiry or admin unlock."""

    __tablename__ = "otp_lockouts"

    email: Mapped[str] = mapped_column(String(255), primary_key=True)
    keycloak_sub: Mapped[str | None] = mapped_column(String(255), nullable=True)
    failed_attempts_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    unlocked_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    unlocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False
    )


class CameraStream(Base):
    """Registered live camera stream (RTSP/ONVIF, USB webcam, or local MP4 simulator)."""

    __tablename__ = "camera_streams"
    __table_args__ = (
        CheckConstraint(
            "protocol IN ('rtsp', 'onvif', 'webcam', 'mp4_simulator')",
            name="ck_camera_stream_protocol",
        ),
        CheckConstraint(
            "status IN ('live', 'degraded', 'offline', 'paused')",
            name="ck_camera_stream_status",
        ),
        Index("ix_camera_streams_tenant_machine", "tenant_id", "machine_asset_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    machine_asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    protocol: Mapped[str] = mapped_column(String(30), nullable=False, default="mp4_simulator")
    stream_uri: Mapped[str] = mapped_column(String(500), nullable=False)
    target_fps: Mapped[float] = mapped_column(Float, nullable=False, default=2.0)
    screening_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.35)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="live")
    last_frame_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class ZoneTerminal(Base):
    """Shop-floor HMI & PA audio terminal bound to a Zone for <2s containment alerts."""

    __tablename__ = "zone_terminals"
    __table_args__ = (
        UniqueConstraint("tenant_id", "terminal_code", name="uq_zone_terminal_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    zone_asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    terminal_code: Mapped[str] = mapped_column(String(100), nullable=False)
    tts_voice: Mapped[str] = mapped_column(String(80), nullable=False, default="en-US")
    tts_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.95)
    qe_emails_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    maint_emails_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    ws_connected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class MediaArtifact(Base):
    """Immutable SHA-256 tracked image, video, keyframe, or clip artifact in local storage."""

    __tablename__ = "media_artifacts"
    __table_args__ = (
        CheckConstraint(
            "artifact_type IN ('raw_image', 'raw_video', 'keyframe', "
            "'annotated_frame', 'event_clip')",
            name="ck_media_artifact_type",
        ),
        Index("ix_media_artifacts_inspection", "inspection_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    inspection_id: Mapped[str] = mapped_column(
        ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False
    )
    artifact_type: Mapped[str] = mapped_column(String(40), nullable=False)
    storage_rel_path: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(80), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    width_px: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    height_px: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fps: Mapped[float | None] = mapped_column(Float, nullable=True)
    frame_timestamp_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class GeminiAnalysis(Base):
    """Structured Stage 2 Google Gemini multimodal reasoning output with epistemic tag."""

    __tablename__ = "gemini_analyses"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('INFO', 'WARNING', 'CRITICAL_STOP')",
            name="ck_gemini_severity",
        ),
        CheckConstraint(
            "status IN ('completed', 'fallback_human_review')",
            name="ck_gemini_status",
        ),
        Index("ix_gemini_inspection", "inspection_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    inspection_id: Mapped[str] = mapped_column(
        ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False
    )
    gemini_model: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False, default="v2.0")
    schema_version: Mapped[str] = mapped_column(String(40), nullable=False, default="2026-12")
    defect_category: Mapped[str] = mapped_column(String(60), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    visual_citations_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    advisory_hypotheses_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    containment_actions_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    visual_evidence_summary: Mapped[str] = mapped_column(Text, nullable=False)
    raw_response_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="completed")
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class AlertEvent(Base):
    """Sub-2-second shop-floor containment alert with SLA milestone timestamps."""

    __tablename__ = "alert_events"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('INFO', 'WARNING', 'CRITICAL_STOP')",
            name="ck_alert_event_severity",
        ),
        CheckConstraint(
            "status IN ('open', 'acknowledged', 'escalated', 'resolved')",
            name="ck_alert_event_status",
        ),
        Index("ix_alert_events_tenant_status", "tenant_id", "status", "detected_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    zone_asset_id: Mapped[str | None] = mapped_column(
        ForeignKey("assets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    machine_asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    inspection_id: Mapped[str] = mapped_column(
        ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    gemini_analysis_id: Mapped[str | None] = mapped_column(
        ForeignKey("gemini_analyses.id", ondelete="SET NULL"), nullable=True
    )
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    defect_category: Mapped[str] = mapped_column(String(60), nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    deduplicated_parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("alert_events.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    acknowledged_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    machine_stopped_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ack_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class NotificationDelivery(Base):
    """Per-channel (email, ws_hmi, tts_pa) delivery audit & latency record."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        CheckConstraint(
            "channel IN ('email', 'ws_hmi', 'tts_pa')",
            name="ck_notification_channel",
        ),
        CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'retried', 'deduplicated')",
            name="ck_notification_delivery_status",
        ),
        Index("ix_notification_deliveries_alert", "alert_event_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    alert_event_id: Mapped[str] = mapped_column(
        ForeignKey("alert_events.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    recipient: Mapped[str] = mapped_column(String(254), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    dispatched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
