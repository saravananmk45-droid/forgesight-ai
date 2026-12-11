"""Validated API request and response schemas."""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RFC3339_TIMESTAMP = re.compile(
    r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})\Z"
)


class AssetCreate(BaseModel):
    external_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    asset_type: Literal["plant", "line", "workstation", "machine"] = "workstation"


class AssetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    external_id: str
    name: str
    asset_type: str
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
    api_key: str = Field(min_length=32, max_length=256)


class PredictionRead(BaseModel):
    status: str
    model_version: str | None = None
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
