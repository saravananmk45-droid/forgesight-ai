"""Initial transactional domain model; media bytes live outside SQL."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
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


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "external_id", name="uq_asset_tenant_external"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(40), nullable=False, default="workstation")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )

    inspections: Mapped[list["Inspection"]] = relationship(back_populates="asset")
    measurements: Mapped[list["ProcessMeasurement"]] = relationship(back_populates="asset")


class ProcessMeasurement(Base):
    """Immutable source observation; engineering interpretation is deliberately separate."""

    __tablename__ = "process_measurements"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "asset_id", "source_system", "source_id", "parameter",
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
    source_id: Mapped[str] = mapped_column(String(200), nullable=False)
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    batch_id: Mapped[str] = mapped_column(String(100), nullable=False)
    image_key: Mapped[str] = mapped_column(String(500), nullable=False)
    image_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    image_width: Mapped[int] = mapped_column(Integer, nullable=False)
    image_height: Mapped[int] = mapped_column(Integer, nullable=False)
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
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)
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


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(200), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)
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
