"""Validated API request and response schemas."""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RFC3339_TIMESTAMP = re.compile(
    r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})\Z"
)


class TenantCreate(BaseModel):
    id: str = Field(min_length=2, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{1,99}$")
    name: str = Field(min_length=2, max_length=200)


class TenantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    status: str
    created_at: datetime


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    email: str = Field(min_length=5, max_length=255)
    display_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=12, max_length=256)
    roles: list[str] = Field(min_length=1, max_length=8)


class UserStatusUpdate(BaseModel):
    status: Literal["active", "disabled", "locked"]
    reason: str = Field(min_length=3, max_length=500)


class UserRead(BaseModel):
    id: str
    tenant_id: str
    username: str
    email: str
    display_name: str
    status: str
    roles: list[str]
    created_at: datetime
    employee_id: str | None = None
    phone_number: str | None = None
    department: str | None = None
    designation: str | None = None
    plant_id: str | None = None
    zone_ids: list[str] = Field(default_factory=list)
    shift: str | None = None
    profile_completed: bool = False
    keycloak_user_id: str | None = None
    keycloak_sync_status: str = "pending"
    keycloak_sync_detail: str | None = None


class AssetCreate(BaseModel):
    external_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    asset_type: Literal["plant", "line", "zone", "workstation", "machine"] = "workstation"
    parent_external_id: str | None = Field(default=None, min_length=1, max_length=100)
    manufacturing_stage: str | None = Field(default=None, max_length=40)


class AssetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    external_id: str
    name: str
    asset_type: str
    parent_id: str | None = None
    manufacturing_stage: str | None = None
    lifecycle_status: str = "active"
    created_at: datetime


class ProductCreate(BaseModel):
    product_code: str = Field(min_length=1, max_length=100)
    variant_code: str = Field(default="default", min_length=1, max_length=100)
    revision: str = Field(default="1.0", min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    effective_from: datetime | None = None
    effective_to: datetime | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> "ProductCreate":
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_to <= self.effective_from
        ):
            raise ValueError("effective_to must be after effective_from")
        return self


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    product_code: str
    variant_code: str
    revision: str
    name: str
    status: str
    effective_from: datetime
    effective_to: datetime | None
    created_at: datetime


class ComponentCreate(BaseModel):
    component_code: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    revision: str = Field(default="1.0", min_length=1, max_length=40)
    effective_from: datetime | None = None
    effective_to: datetime | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> "ComponentCreate":
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_to <= self.effective_from
        ):
            raise ValueError("effective_to must be after effective_from")
        return self


class ComponentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    product_id: str
    component_code: str
    name: str
    revision: str
    status: str
    effective_from: datetime
    effective_to: datetime | None
    created_at: datetime


class BatchCreate(BaseModel):
    asset_external_id: str = Field(min_length=1, max_length=100)
    product_id: str | None = None
    batch_code: str = Field(min_length=1, max_length=100)
    source_system: str = Field(default="manual", min_length=1, max_length=100)


class BatchStatusUpdate(BaseModel):
    status: Literal["open", "completed", "on_hold", "closed"]


class BatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    asset_id: str
    product_id: str | None
    batch_code: str
    source_system: str
    status: str
    started_at: datetime
    ended_at: datetime | None
    created_at: datetime


class MaintenanceCreate(BaseModel):
    source_system: str = Field(min_length=1, max_length=100)
    source_id: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=80)
    summary: str = Field(min_length=3, max_length=1000)
    occurred_at: datetime
    ended_at: datetime | None = None


class MaintenanceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    asset_id: str
    source_system: str
    source_id: str
    category: str
    summary: str
    occurred_at: datetime
    ended_at: datetime | None
    created_at: datetime


class ProcessMeasurementCreate(BaseModel):
    source_system: str = Field(min_length=1, max_length=100)
    source_id: str = Field(min_length=1, max_length=200)
    parameter: str = Field(min_length=1, max_length=100)
    # A decimal string avoids an implicit binary-float round trip at the API boundary.
    value: str = Field(min_length=1, max_length=64)
    unit: str = Field(min_length=1, max_length=40)
    observed_at: str = Field(
        min_length=20,
        max_length=40,
        description=(
            "RFC 3339 timestamp with an explicit UTC offset and no more than six fractional "
            "second digits (database timestamp precision is microseconds)."
        ),
    )
    quality_flag: Literal["valid", "estimated", "suspect", "invalid", "unknown"]

    @field_validator("value")
    @classmethod
    def validate_decimal_value(cls, value: str) -> str:
        try:
            parsed = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError("value must be a decimal string") from exc
        if not parsed.is_finite() or len(parsed.as_tuple().digits) > 38:
            raise ValueError("value must be finite and contain at most 38 significant digits")
        exponent = parsed.as_tuple().exponent
        if isinstance(exponent, int) and max(0, -exponent) > 18:
            raise ValueError("value may contain at most 18 decimal places")
        if parsed != 0 and parsed.adjusted() > 37:
            raise ValueError("value magnitude exceeds 38 integer digits")
        if not value.strip() or value != value.strip():
            raise ValueError("value cannot contain surrounding whitespace")
        return value

    @field_validator("unit", "parameter", "source_system", "source_id")
    @classmethod
    def reject_blank_identifiers(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value cannot be blank")
        return value

    @field_validator("observed_at")
    @classmethod
    def require_explicit_source_timezone(cls, value: str) -> str:
        if not RFC3339_TIMESTAMP.fullmatch(value):
            raise ValueError(
                "observed_at must be RFC 3339 with at most six fractional-second digits"
            )
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("observed_at must be an ISO 8601 timestamp") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("observed_at must include a timezone offset")
        return value


class ProcessMeasurementRead(BaseModel):
    id: str
    asset_external_id: str
    source_system: str
    source_id: str
    parameter: str
    value: str
    unit: str
    observed_at: str
    received_at: datetime
    quality_flag: str
    arrival_status: Literal["in_order", "late_arrival"]
    unit_status: Literal["unverified"] = "unverified"
    clock_status: Literal["not_assessed"] = "not_assessed"
    range_status: Literal["not_assessed"] = "not_assessed"
    assessment_status: Literal["not_assessed"] = "not_assessed"


class ProcessMeasurementAssociationCreate(BaseModel):
    measurement_id: str = Field(min_length=36, max_length=36)
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("reason")
    @classmethod
    def reject_blank_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reason cannot be blank")
        return value


class ProcessMeasurementAssociationRetraction(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("reason")
    @classmethod
    def reject_blank_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reason cannot be blank")
        return value


class ProcessMeasurementAssociationRead(BaseModel):
    id: str
    inspection_id: str
    basis: Literal["operator_asserted"]
    reason: str
    actor: str
    status: Literal["active", "retracted"]
    created_at: datetime
    retracted_at: datetime | None
    retracted_reason: str | None
    retracted_by: str | None
    measurement: ProcessMeasurementRead


class ReviewCreate(BaseModel):
    disposition: Literal[
        "confirmed_defect", "false_positive", "inconclusive", "escalation_requested"
    ]
    reason: str = Field(min_length=3, max_length=1000)


class LoginRequest(BaseModel):
    api_key: str | None = Field(default=None, min_length=32, max_length=256)
    username: str | None = Field(default=None, min_length=2, max_length=100)
    password: str | None = Field(default=None, min_length=8, max_length=256)

    @model_validator(mode="after")
    def require_supported_credentials(self) -> "LoginRequest":
        has_api_key = self.api_key is not None
        has_user_pass = self.username is not None and self.password is not None
        if not has_api_key and not has_user_pass:
            raise ValueError("Provide either api_key or username and password")
        return self


class PredictionRead(BaseModel):
    status: str
    model_version: str | None = None
    artifact_sha256: str | None = None
    dataset_manifest_sha256: str | None = None
    score: float | None = None
    threshold: float | None = None
    evidence: list[dict[str, int | float]] = Field(default_factory=list)
    limitation: str
    latency_ms: int | None = None


class InspectionRead(BaseModel):
    id: str
    source_id: str
    asset_id: str
    asset_external_id: str
    product_code: str
    batch_id: str
    image_sha256: str
    image_width: int
    image_height: int
    status: str
    created_at: datetime
    prediction: PredictionRead | None = None


class InspectionSummaryRead(BaseModel):
    total: int
    needs_review: int
    by_status: dict[str, int]


class ReviewRead(BaseModel):
    id: str
    inspection_id: str
    disposition: str
    reason: str
    reviewer: str
    created_at: datetime


class DatasetCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    domain_stage: Literal[
        "stamping", "body_shop", "paint", "assembly", "eol", "process", "benchmark"
    ] = "benchmark"
    description: str = Field(default="", max_length=1000)


class DatasetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    domain_stage: str
    description: str
    created_by: str
    created_at: datetime


class DatasetVersionCreate(BaseModel):
    version: str = Field(min_length=1, max_length=80)
    source_url: str = Field(min_length=1, max_length=500)
    license_id: str = Field(min_length=1, max_length=200)
    rights_reference: str = Field(min_length=1, max_length=500)
    rights_reviewed: bool
    acquisition_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    manifest_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    manifest_path: str = Field(default="", max_length=500)
    image_count: int = Field(ge=0)
    normal_count: int = Field(ge=0)
    anomaly_count: int = Field(ge=0)
    split_counts: dict[str, int] = Field(default_factory=dict)
    status: Literal["draft", "validated", "approved", "retired"] = "validated"


class DatasetVersionRead(BaseModel):
    id: str
    dataset_id: str
    version: str
    source_url: str
    license_id: str
    rights_reference: str
    rights_reviewed: bool
    acquisition_date: str
    manifest_sha256: str
    manifest_path: str
    image_count: int
    normal_count: int
    anomaly_count: int
    split_counts: dict[str, int]
    status: str
    created_by: str
    created_at: datetime


class AIModelCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    task_type: Literal["anomaly", "classification", "detection", "segmentation", "forecast"] = (
        "anomaly"
    )
    asset_external_id: str | None = None
    product_code: str | None = Field(default=None, min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)


class AIModelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    task_type: str
    asset_id: str | None
    product_code: str | None
    description: str
    created_by: str
    created_at: datetime


class ModelVersionCreate(BaseModel):
    dataset_version_id: str | None = None
    version: str = Field(min_length=1, max_length=80)
    artifact_path: str = Field(min_length=1, max_length=500)
    artifact_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    preprocessing_version: str = Field(default="grayscale-64x64-v1", min_length=1, max_length=100)
    threshold: float = Field(default=0.35, ge=0.0, le=1.0)
    metrics: dict[str, object] = Field(default_factory=dict)
    intended_use: str = Field(min_length=3, max_length=500)
    limitations: str = Field(min_length=3, max_length=1000)


class ModelVersionTransition(BaseModel):
    target_status: Literal["evaluated", "approved", "deployed", "retired", "rejected"]
    approval_id: str | None = None


class ModelVersionRead(BaseModel):
    id: str
    ai_model_id: str
    dataset_version_id: str | None
    version: str
    artifact_path: str
    artifact_sha256: str
    preprocessing_version: str
    threshold: float
    metrics: dict[str, object]
    intended_use: str
    limitations: str
    status: str
    created_by: str
    created_at: datetime


class ApprovalCreate(BaseModel):
    target_type: Literal[
        "model_version", "workflow_execution", "disposition_override", "adaptive_plan"
    ]
    target_id: str = Field(min_length=1, max_length=100)
    artifact_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    scope_summary: str = Field(min_length=3, max_length=300)
    reason: str = Field(min_length=5, max_length=1000)
    expires_at: datetime | None = None


class ApprovalDecide(BaseModel):
    decision: Literal["approved", "rejected", "invalidated"]
    artifact_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    decision_reason: str = Field(min_length=5, max_length=1000)


class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    target_type: str
    target_id: str
    artifact_sha256: str
    scope_summary: str
    reason: str
    requested_by: str
    approver_actor: str | None
    decision: str
    decision_reason: str | None
    expires_at: datetime | None
    created_at: datetime
    decided_at: datetime | None


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    entity_type: Literal["inspection", "investigation", "model_release", "adaptive_plan"]
    escalation_minutes: int = Field(default=120, ge=5, le=43_200)


class WorkflowRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    entity_type: str
    escalation_minutes: int
    is_active: bool
    created_at: datetime


class WorkflowExecutionCreate(BaseModel):
    workflow_id: str | None = None
    target_type: str = Field(min_length=2, max_length=60)
    target_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=3, max_length=250)
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    assignee_username: str | None = None
    due_at: datetime | None = None


class WorkflowExecutionTransition(BaseModel):
    target_status: Literal[
        "assigned", "investigating", "pending_approval", "escalated", "closed", "rejected"
    ]
    assignee_username: str | None = None
    reason: str = Field(min_length=3, max_length=1000)


class WorkflowExecutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workflow_id: str | None
    target_type: str
    target_id: str
    title: str
    status: str
    priority: str
    assignee_user_id: str | None
    due_at: datetime | None
    created_by: str
    created_at: datetime
    closed_at: datetime | None


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    recipient_user_id: str | None
    channel: str
    event_type: str
    target_id: str
    message: str
    delivery_status: str
    retry_count: int
    created_at: datetime
    acknowledged_at: datetime | None


class InspectionReportRead(BaseModel):
    tenant_id: str
    from_date: datetime | None
    to_date: datetime | None
    total_inspections: int
    by_status: dict[str, int]
    total_reviews: int
    reviews_by_disposition: dict[str, int]
    unresolved_inspections: int
    open_investigations: int


class ProcessFingerprintCreate(BaseModel):
    asset_external_id: str = Field(min_length=1, max_length=100)
    product_code: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=60)


class ProcessFingerprintRead(BaseModel):
    id: str
    asset_id: str
    asset_external_id: str
    product_code: str
    version: str
    envelope: dict[str, object]
    artifact_sha256: str
    sample_count: int
    status: str
    created_by: str
    created_at: datetime


class QualityForecastCreate(BaseModel):
    asset_external_id: str = Field(min_length=1, max_length=100)
    product_code: str = Field(min_length=1, max_length=100)
    horizon_inspections: int = Field(default=20, ge=5, le=200)


class QualityForecastRead(BaseModel):
    id: str
    asset_id: str
    asset_external_id: str
    product_code: str
    horizon_inspections: int
    sample_count: int
    status: str
    slope_per_inspection: float | None
    projected_score: float | None
    uncertainty_lower: float | None
    uncertainty_upper: float | None
    risk_band: str
    summary: dict[str, object]
    epistemic_notice: str
    created_by: str
    created_at: datetime


class InvestigationPacketCreate(BaseModel):
    inspection_id: str = Field(min_length=1, max_length=36)


class InvestigationPacketRead(BaseModel):
    id: str
    inspection_id: str
    summary: dict[str, object]
    candidate_factors: list[dict[str, object]]
    epistemic_notice: str
    created_by: str
    created_at: datetime


class AdaptivePlanCreate(BaseModel):
    asset_external_id: str = Field(min_length=1, max_length=100)
    product_code: str = Field(min_length=1, max_length=100)
    mandatory_floor: float = Field(default=0.2, ge=0.1, le=1.0)


class AdaptivePlanApprove(BaseModel):
    decision: Literal["approved", "rejected"]
    rationale: str = Field(min_length=5, max_length=1000)


class AdaptivePlanRead(BaseModel):
    id: str
    asset_id: str
    asset_external_id: str
    product_code: str
    mandatory_floor: float
    recommended_rate: float
    rationale: str
    evidence: dict[str, object]
    status: str
    proposed_by: str
    approved_by: str | None
    created_at: datetime
    decided_at: datetime | None


class QualityMemoryCreate(BaseModel):
    inspection_id: str = Field(min_length=1, max_length=36)
    review_id: str = Field(min_length=1, max_length=36)
    defect_category: str = Field(min_length=2, max_length=100)
    notes: str = Field(default="", max_length=1000)


class QualityMemoryAdjudicate(BaseModel):
    adjudication_status: Literal["adjudicated", "promoted", "rejected"]
    promoted_dataset_version_id: str | None = None
    notes: str = Field(min_length=3, max_length=1000)


class QualityMemoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    inspection_id: str
    review_id: str
    defect_category: str
    adjudication_status: str
    adjudicated_by: str | None
    promoted_dataset_version_id: str | None
    notes: str
    created_at: datetime


class SimulationRunCreate(BaseModel):
    asset_external_id: str = Field(min_length=1, max_length=100)
    product_code: str = Field(min_length=1, max_length=100)
    scenario_name: str = Field(min_length=3, max_length=200)
    proposed_parameters: dict[str, float] = Field(min_length=1)


class SimulationRunRead(BaseModel):
    id: str
    asset_id: str
    asset_external_id: str
    product_code: str
    scenario_name: str
    inputs: dict[str, object]
    outputs: dict[str, object]
    uncertainty_notice: str
    created_by: str
    created_at: datetime


class EmailOtpLoginStartRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=256)
    scope: Literal["workspace", "admin", "unified"] = "unified"


class EmailOtpLoginStartResponse(BaseModel):
    status: Literal["otp_required"]
    challenge_id: str
    masked_email: str
    expires_in_seconds: int
    resend_cooldown_seconds: int
    max_attempts: int


class EmailOtpResendRequest(BaseModel):
    challenge_id: str = Field(min_length=8, max_length=64)
    scope: Literal["workspace", "admin", "unified"] = "unified"


class EmailOtpVerifyRequest(BaseModel):
    challenge_id: str = Field(min_length=8, max_length=64)
    otp_code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")
    scope: Literal["workspace", "admin", "unified"] = "unified"


class RoleSummaryRead(BaseModel):
    role_name: str
    description: str
    user_count: int
    active_user_count: int
    tenant_count: int


class TenantSummaryRead(BaseModel):
    tenant_id: str
    tenant_name: str
    status: str
    created_at: datetime
    user_count: int
    active_user_count: int
    asset_count: int
    inspection_count: int
    anomaly_count: int
    unresolved_inspections: int
    review_count: int
    open_workflows: int
    dataset_count: int
    model_count: int
    quality_memory_count: int
    anomaly_rate: float


class PlatformActivityRead(BaseModel):
    id: str
    tenant_id: str
    actor: str
    action: str
    target_id: str
    created_at: datetime


class PlatformOverviewRead(BaseModel):
    total_tenants: int
    active_tenants: int
    total_users: int
    active_users: int
    disabled_users: int
    total_assets: int
    total_inspections: int
    unresolved_inspections: int
    total_reviews: int
    open_workflows: int
    total_datasets: int
    total_models: int
    total_quality_memory_entries: int
    role_summaries: list[RoleSummaryRead]
    tenant_summaries: list[TenantSummaryRead]
    recent_activity: list[PlatformActivityRead]


class TenantDrilldownUserRead(BaseModel):
    id: str
    username: str
    email: str
    display_name: str
    status: str
    roles: list[str]
    created_at: datetime


class TenantDrilldownRead(BaseModel):
    summary: TenantSummaryRead
    by_inspection_status: dict[str, int]
    reviews_by_disposition: dict[str, int]
    role_counts: dict[str, int]
    users: list[TenantDrilldownUserRead]
    recent_activity: list[PlatformActivityRead]


class OtpConfigRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    otp_expiry_seconds: int
    resend_cooldown_seconds: int
    max_verification_attempts: int
    lockout_duration_seconds: int
    auto_unlock_enabled: bool
    updated_by: str
    updated_at: datetime


class OtpConfigUpdate(BaseModel):
    otp_expiry_seconds: int = Field(ge=60, le=1800)
    resend_cooldown_seconds: int = Field(ge=15, le=600)
    max_verification_attempts: int = Field(ge=1, le=10)
    lockout_duration_seconds: int = Field(ge=60, le=604800)
    auto_unlock_enabled: bool = True


class OtpLockoutRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    email: str
    failed_attempts_total: int
    locked_until: datetime | None
    last_failed_at: datetime | None
    unlocked_by: str | None
    unlocked_at: datetime | None


class OtpPolicyBundleRead(BaseModel):
    config: OtpConfigRead
    active_lockouts: list[OtpLockoutRead]


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: str = Field(min_length=5, max_length=255)
    employee_id: str = Field(min_length=2, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    password: str = Field(min_length=12, max_length=256)
    requested_role: Literal[
        "plant_admin",
        "quality_engineer",
        "machine_operator",
        "maintenance_engineer",
        "ml_engineer",
        "compliance_auditor",
    ] = "machine_operator"
    plant_id: str | None = Field(default="PLANT-01", max_length=100)
    zone_ids: list[str] = Field(default_factory=list)
    shift: Literal["day_a", "swing_b", "night_c"] = "day_a"


class CameraStreamCreate(BaseModel):
    machine_external_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=2, max_length=200)
    protocol: Literal["rtsp", "onvif", "webcam", "mp4_simulator"] = "mp4_simulator"
    stream_uri: str = Field(min_length=3, max_length=500)
    target_fps: float = Field(default=2.0, ge=0.5, le=10.0)
    screening_threshold: float = Field(default=0.35, ge=0.05, le=0.95)


class CameraStreamUpdate(BaseModel):
    status: Literal["live", "degraded", "offline", "paused"] | None = None
    target_fps: float | None = Field(default=None, ge=0.5, le=10.0)
    screening_threshold: float | None = Field(default=None, ge=0.05, le=0.95)


class CameraStreamRead(BaseModel):
    id: str
    machine_asset_id: str
    machine_external_id: str
    zone_external_id: str | None = None
    name: str
    protocol: str
    stream_uri_redacted: str
    target_fps: float
    screening_threshold: float
    status: str
    last_frame_at: datetime | None = None
    consecutive_failures: int
    created_at: datetime


class ZoneTerminalCreate(BaseModel):
    zone_external_id: str = Field(min_length=1, max_length=100)
    terminal_code: str = Field(min_length=2, max_length=100)
    tts_voice: str = Field(default="en-US", max_length=80)
    tts_rate: float = Field(default=0.95, ge=0.5, le=1.5)
    qe_emails: list[str] = Field(default_factory=list)
    maint_emails: list[str] = Field(default_factory=list)


class ZoneTerminalRead(BaseModel):
    id: str
    zone_asset_id: str
    zone_external_id: str
    terminal_code: str
    tts_voice: str
    tts_rate: float
    qe_emails: list[str]
    maint_emails: list[str]
    ws_connected: bool
    last_heartbeat_at: datetime | None = None
    created_at: datetime


class MediaArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    inspection_id: str
    artifact_type: str
    mime_type: str
    byte_size: int
    sha256: str
    width_px: int
    height_px: int
    duration_ms: int | None = None
    fps: float | None = None
    frame_timestamp_ms: int | None = None
    created_at: datetime


class GeminiAnalysisRead(BaseModel):
    id: str
    inspection_id: str
    gemini_model: str
    prompt_version: str
    schema_version: str
    defect_category: str
    severity: str
    confidence_score: float
    visual_citations: dict[str, object]
    advisory_hypotheses: list[dict[str, object]]
    containment_actions: list[str]
    visual_evidence_summary: str
    raw_response_sha256: str
    status: str
    latency_ms: float
    created_at: datetime


class NotificationDeliveryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    alert_event_id: str
    channel: str
    recipient: str
    status: str
    retry_count: int
    latency_ms: float
    error_detail: str | None = None
    dispatched_at: datetime


class AlertEventRead(BaseModel):
    id: str
    zone_external_id: str | None = None
    machine_external_id: str
    inspection_id: str
    gemini_analysis_id: str | None = None
    severity: str
    defect_category: str
    deduplicated_parent_id: str | None = None
    status: str
    detected_at: datetime
    acknowledged_by: str | None = None
    acknowledged_at: datetime | None = None
    machine_stopped_at: datetime | None = None
    ack_note: str | None = None
    resolved_by: str | None = None
    resolved_at: datetime | None = None
    resolution_note: str | None = None
    deliveries: list[NotificationDeliveryRead] = Field(default_factory=list)


class AlertAcknowledgeRequest(BaseModel):
    machine_stopped_confirmed: bool = True
    note: str = Field(default="", max_length=500)


class AlertResolveRequest(BaseModel):
    disposition: Literal[
        "confirmed_defect", "false_positive", "inconclusive", "escalation_requested"
    ]
    note: str = Field(min_length=3, max_length=500)


class PasswordlessOtpRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class PasswordlessOtpResendRequest(BaseModel):
    challenge_id: str | None = Field(default=None, min_length=1, max_length=64)
    email: str | None = Field(default=None, min_length=5, max_length=255)

    @model_validator(mode="after")
    def require_challenge_or_email(self) -> "PasswordlessOtpResendRequest":
        if not self.challenge_id and not self.email:
            raise ValueError("challenge_id or email is required")
        return self


class PasswordlessOtpVerifyRequest(BaseModel):
    challenge_id: str | None = Field(default=None, min_length=1, max_length=64)
    email: str | None = Field(default=None, min_length=5, max_length=255)
    otp_code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")

    @model_validator(mode="after")
    def require_challenge_or_email(self) -> "PasswordlessOtpVerifyRequest":
        if not self.challenge_id and not self.email:
            raise ValueError("challenge_id or email is required")
        return self


class PasswordlessOtpVerifyResponse(BaseModel):
    status: str
    actor: str
    email: str
    tenant_id: str
    roles: list[str]
    profile_completed: bool
    redirect_to: str


class UserProfileUpdateRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    employee_id: str = Field(min_length=2, max_length=100)
    phone_number: str = Field(default="", max_length=40)
    department: str = Field(default="", max_length=120)
    designation: str = Field(default="", max_length=120)
    plant_id: str = Field(default="PLANT-01", max_length=100)
    shift: Literal["day_a", "swing_b", "night_c"] = "day_a"


class AdminProvisionUserRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=256)
    role: Literal[
        "platform_super_admin",
        "plant_admin",
        "quality_engineer",
        "machine_operator",
        "maintenance_engineer",
        "ml_engineer",
        "compliance_auditor",
    ]
    tenant_id: str | None = Field(default=None, min_length=2, max_length=100)
    plant_id: str = Field(default="PLANT-01", max_length=100)
    zone_ids: list[str] = Field(default_factory=list)
    department: str = Field(default="Shop Floor Operations", max_length=120)
    designation: str = Field(default="", max_length=120)
    shift: Literal["day_a", "swing_b", "night_c"] = "day_a"
    employee_id: str | None = Field(default=None, max_length=100)
    phone_number: str | None = Field(default=None, max_length=40)
