"""Pure domain engines for ForgeSight AI's six differentiating intelligence pillars.

Every module enforces strict epistemic boundaries:
- Correlation and temporal co-occurrence never assert root cause (AI-003).
- Adaptive cadence recommendations never breach the mandatory sampling floor (SAFE-001).
- Sparse series (<5 observations) suppress horizon forecasts (FR-012).
- Out-of-domain simulation inputs are rejected cleanly (FR-015).
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from forgesight.models import (
    Asset,
    Inspection,
    MaintenanceRecord,
    ProcessFingerprint,
    ProcessMeasurement,
    ProcessMeasurementAssociation,
    QualityForecast,
)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _safe_float(raw: str) -> float | None:
    try:
        val = float(Decimal(raw))
    except (InvalidOperation, ValueError):
        return None
    return val if np.isfinite(val) else None


def build_process_fingerprint_envelope(
    session: Session,
    *,
    tenant_id: str,
    asset: Asset,
    product_code: str,
) -> tuple[dict[str, object], int, str]:
    rows = session.scalars(
        select(ProcessMeasurement)
        .where(
            ProcessMeasurement.tenant_id == tenant_id,
            ProcessMeasurement.asset_id == asset.id,
            ProcessMeasurement.quality_flag != "invalid",
        )
        .order_by(ProcessMeasurement.observed_at.asc())
    ).all()

    grouped: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for row in rows:
        num = _safe_float(row.value_raw)
        if num is not None:
            grouped[row.parameter].append((num, row.unit))

    parameters: dict[str, dict[str, object]] = {}
    for param, pairs in sorted(grouped.items()):
        units = sorted({unit for _, unit in pairs})
        if len(units) > 1:
            parameters[param] = {
                "status": "mixed_units",
                "units_observed": units,
                "count": len(pairs),
                "note": "Heterogeneous units observed; envelope suppressed to avoid unit mix.",
            }
            continue
        vals = np.asarray([val for val, _ in pairs], dtype=np.float64)
        if len(vals) < 3:
            parameters[param] = {
                "status": "sparse_insufficient_data",
                "unit": units[0],
                "count": int(len(vals)),
                "note": "Requires at least 3 valid measurements to establish nominal bounds.",
            }
            continue
        q25, med, q75 = np.percentile(vals, [25, 50, 75])
        p05, p95 = np.percentile(vals, [5, 95])
        parameters[param] = {
            "status": "enveloped",
            "unit": units[0],
            "unit_status": "consistent_unverified",
            "count": int(len(vals)),
            "median": round(float(med), 6),
            "iqr": round(float(q75 - q25), 6),
            "p05": round(float(p05), 6),
            "p95": round(float(p95), 6),
            "min": round(float(np.min(vals)), 6),
            "max": round(float(np.max(vals)), 6),
        }

    envelope: dict[str, object] = {
        "asset_external_id": asset.external_id,
        "product_code": product_code,
        "total_measurements": len(rows),
        "parameters": parameters,
        "epistemic_notice": (
            "Nominal telemetry envelope derived from historical process readings only; "
            "units remain unverified unless mapped in plant configuration."
        ),
    }
    serialized = json.dumps(envelope, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return envelope, len(rows), digest


def compute_degradation_forecast(
    session: Session,
    *,
    tenant_id: str,
    asset: Asset,
    product_code: str,
    horizon_inspections: int,
) -> dict[str, object]:
    inspections = session.scalars(
        select(Inspection)
        .options(joinedload(Inspection.prediction))
        .where(
            Inspection.tenant_id == tenant_id,
            Inspection.asset_id == asset.id,
            Inspection.product_code == product_code,
        )
        .order_by(Inspection.created_at.asc())
    ).all()

    scored: list[float] = []
    for insp in inspections:
        pred = insp.prediction
        if (
            pred is not None
            and pred.score is not None
            and pred.status in {"normal_pattern_review", "anomaly_review"}
        ):
            scored.append(float(pred.score))

    if len(scored) < 5:
        return {
            "sample_count": len(scored),
            "status": "insufficient_data",
            "slope_per_inspection": None,
            "projected_score": None,
            "uncertainty_lower": None,
            "uncertainty_upper": None,
            "risk_band": "unknown",
            "summary": {
                "scored_observations": len(scored),
                "minimum_required": 5,
                "reason": "Too few evaluated observations to estimate a quality drift trend.",
            },
            "epistemic_notice": (
                "Insufficient evaluated observations (< 5); degradation forecast is suppressed."
            ),
        }

    y = np.asarray(scored[-100:], dtype=np.float64)
    x = np.arange(len(y), dtype=np.float64)
    slope, intercept = np.polyfit(x, y, 1)
    fitted = slope * x + intercept
    residuals = y - fitted
    std_err = float(np.std(residuals, ddof=1)) if len(y) > 2 else 0.05
    target_x = float(len(y) - 1 + horizon_inspections)
    projected = float(np.clip(slope * target_x + intercept, 0.0, 1.0))
    margin = 1.96 * max(std_err, 0.02)
    lower = float(np.clip(projected - margin, 0.0, 1.0))
    upper = float(np.clip(projected + margin, 0.0, 1.0))

    if projected >= 0.45 or (slope > 0.01 and upper >= 0.55):
        risk_band = "high"
    elif projected >= 0.25 or slope > 0.005:
        risk_band = "elevated"
    else:
        risk_band = "low"

    return {
        "sample_count": int(len(y)),
        "status": "computed",
        "slope_per_inspection": round(float(slope), 6),
        "projected_score": round(projected, 6),
        "uncertainty_lower": round(lower, 6),
        "uncertainty_upper": round(upper, 6),
        "risk_band": risk_band,
        "summary": {
            "window_size": int(len(y)),
            "latest_score": round(float(y[-1]), 6),
            "residual_std": round(std_err, 6),
        },
        "epistemic_notice": (
            "Advisory statistical trend extrapolation only; actual quality trajectories depend "
            "on maintenance, tooling changes, and operator verification."
        ),
    }


def build_investigation_analysis(
    session: Session,
    *,
    tenant_id: str,
    inspection: Inspection,
) -> tuple[dict[str, object], list[dict[str, object]], str]:
    insp_time = _as_utc(inspection.created_at)
    window_start = insp_time - timedelta(minutes=60)
    window_end = insp_time + timedelta(minutes=60)
    maint_start = insp_time - timedelta(hours=24)

    associations = session.scalars(
        select(ProcessMeasurementAssociation)
        .options(joinedload(ProcessMeasurementAssociation.measurement))
        .where(
            ProcessMeasurementAssociation.tenant_id == tenant_id,
            ProcessMeasurementAssociation.inspection_id == inspection.id,
            ProcessMeasurementAssociation.status == "active",
        )
    ).all()

    nearby_measurements = session.scalars(
        select(ProcessMeasurement)
        .where(
            ProcessMeasurement.tenant_id == tenant_id,
            ProcessMeasurement.asset_id == inspection.asset_id,
            ProcessMeasurement.observed_at >= window_start,
            ProcessMeasurement.observed_at <= window_end,
        )
        .order_by(ProcessMeasurement.observed_at.desc())
        .limit(50)
    ).all()

    maintenance = session.scalars(
        select(MaintenanceRecord)
        .where(
            MaintenanceRecord.tenant_id == tenant_id,
            MaintenanceRecord.asset_id == inspection.asset_id,
            MaintenanceRecord.occurred_at >= maint_start,
            MaintenanceRecord.occurred_at <= insp_time,
        )
        .order_by(MaintenanceRecord.occurred_at.desc())
    ).all()

    fingerprint = session.scalar(
        select(ProcessFingerprint)
        .where(
            ProcessFingerprint.tenant_id == tenant_id,
            ProcessFingerprint.asset_id == inspection.asset_id,
            ProcessFingerprint.product_code == inspection.product_code,
        )
        .order_by(ProcessFingerprint.created_at.desc())
        .limit(1)
    )
    fp_params: dict[str, dict[str, object]] = {}
    if fingerprint is not None:
        raw_env = json.loads(fingerprint.envelope_json)
        if isinstance(raw_env, dict) and isinstance(raw_env.get("parameters"), dict):
            fp_params = raw_env["parameters"]

    candidates: list[dict[str, object]] = []
    for maint in maintenance:
        candidates.append(
            {
                "kind": "candidate_factor",
                "factor_type": "recent_maintenance_event",
                "title": f"Recent {maint.category} ({maint.source_id})",
                "strength": 0.7,
                "confidence": "medium",
                "evidence": maint.summary,
            }
        )

    seen_meas: dict[str, ProcessMeasurement] = {}
    for assoc in associations:
        seen_meas[assoc.measurement.id] = assoc.measurement
    for meas in nearby_measurements:
        seen_meas.setdefault(meas.id, meas)

    for meas in seen_meas.values():
        num = _safe_float(meas.value_raw)
        param_env = fp_params.get(meas.parameter)
        if num is not None and param_env and param_env.get("status") == "enveloped":
            med = float(param_env["median"])  # type: ignore[arg-type]
            iqr = max(float(param_env["iqr"]), 1e-3)  # type: ignore[arg-type]
            z_dev = abs(num - med) / iqr
            if z_dev >= 1.5:
                candidates.append(
                    {
                        "kind": "candidate_factor",
                        "factor_type": "telemetry_envelope_deviation",
                        "title": f"{meas.parameter} outside nominal IQR",
                        "strength": round(min(1.0, z_dev / 4.0), 4),
                        "confidence": "medium" if z_dev >= 2.5 else "low",
                        "evidence": (
                            f"Observed {meas.value_raw} {meas.unit} vs median {med} "
                            f"(deviation {z_dev:.2f}x IQR)"
                        ),
                    }
                )
        if meas.quality_flag in {"suspect", "invalid"} or meas.arrival_status == "late_arrival":
            candidates.append(
                {
                    "kind": "candidate_factor",
                    "factor_type": "telemetry_quality_anomaly",
                    "title": f"{meas.parameter} quality={meas.quality_flag}",
                    "strength": 0.4,
                    "confidence": "low",
                    "evidence": (
                        f"Source {meas.source_system}:{meas.source_id} flagged {meas.quality_flag} "
                        f"({meas.arrival_status})"
                    ),
                }
            )

    candidates.sort(key=lambda item: float(item["strength"]), reverse=True)  # type: ignore[arg-type]
    summary = {
        "inspection_status": inspection.status,
        "linked_measurements": len(associations),
        "nearby_measurements": len(nearby_measurements),
        "recent_maintenance_events": len(maintenance),
        "fingerprint_used": fingerprint.version if fingerprint else None,
        "prediction_score": inspection.prediction.score if inspection.prediction else None,
    }
    epistemic_notice = (
        "Candidate factors reflect statistical or temporal co-occurrence only. Correlation does "
        "not prove root cause; human engineering verification is required."
    )
    return summary, candidates, epistemic_notice


def compute_adaptive_cadence_plan(
    session: Session,
    *,
    tenant_id: str,
    asset: Asset,
    product_code: str,
    mandatory_floor: float,
) -> dict[str, object]:
    effective_floor = max(0.10, float(mandatory_floor))
    recent_inspections = session.scalars(
        select(Inspection)
        .where(
            Inspection.tenant_id == tenant_id,
            Inspection.asset_id == asset.id,
            Inspection.product_code == product_code,
        )
        .order_by(Inspection.created_at.desc())
        .limit(20)
    ).all()

    total = len(recent_inspections)
    flagged = sum(i.status == "anomaly_review" for i in recent_inspections)
    anomaly_rate = (flagged / total) if total > 0 else 0.0

    since = datetime.now(UTC) - timedelta(hours=24)
    recent_maint = session.scalar(
        select(MaintenanceRecord)
        .where(
            MaintenanceRecord.tenant_id == tenant_id,
            MaintenanceRecord.asset_id == asset.id,
            MaintenanceRecord.occurred_at >= since,
        )
        .limit(1)
    )
    latest_forecast = session.scalar(
        select(QualityForecast)
        .where(
            QualityForecast.tenant_id == tenant_id,
            QualityForecast.asset_id == asset.id,
            QualityForecast.product_code == product_code,
        )
        .order_by(QualityForecast.created_at.desc())
        .limit(1)
    )
    high_risk = latest_forecast is not None and latest_forecast.risk_band == "high"

    reasons: list[str] = []
    if recent_maint is not None:
        reasons.append(f"Recent maintenance ({recent_maint.source_id}) requires 100% check.")
        raw_rate = 1.0
    elif anomaly_rate >= 0.15 or high_risk:
        reasons.append("Elevated anomaly or forecast risk requires 100% check.")
        raw_rate = 1.0
    elif total < 5:
        reasons.append("Sparse inspection history (<5); retaining conservative 100% check.")
        raw_rate = 1.0
    elif anomaly_rate > 0.05:
        reasons.append(f"Moderate anomaly rate ({anomaly_rate:.1%}); stepping up inspection.")
        raw_rate = min(1.0, max(effective_floor, 0.5 + anomaly_rate))
    else:
        reasons.append(
            f"Stable baseline ({anomaly_rate:.1%} anomalies); honoring mandatory floor "
            f"{effective_floor:.2f}."
        )
        raw_rate = effective_floor

    recommended_rate = round(float(np.clip(raw_rate, effective_floor, 1.0)), 4)
    return {
        "mandatory_floor": effective_floor,
        "recommended_rate": recommended_rate,
        "rationale": " ".join(reasons),
        "evidence": {
            "window_inspections": total,
            "flagged_anomalies": flagged,
            "anomaly_rate": round(anomaly_rate, 4),
            "recent_maintenance_24h": recent_maint is not None,
            "forecast_risk_band": latest_forecast.risk_band if latest_forecast else "none",
            "requires_human_approval": True,
        },
    }


def evaluate_what_if_simulation(
    session: Session,
    *,
    tenant_id: str,
    asset: Asset,
    product_code: str,
    proposed_parameters: dict[str, float],
) -> tuple[dict[str, object], dict[str, object], str]:
    rows = session.scalars(
        select(ProcessMeasurement)
        .where(
            ProcessMeasurement.tenant_id == tenant_id,
            ProcessMeasurement.asset_id == asset.id,
            ProcessMeasurement.quality_flag != "invalid",
        )
        .order_by(ProcessMeasurement.observed_at.asc())
    ).all()

    grouped: dict[str, list[float]] = defaultdict(list)
    units_by_param: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        num = _safe_float(row.value_raw)
        if num is not None:
            grouped[row.parameter].append(num)
            units_by_param[row.parameter].add(row.unit)

    inspections = session.scalars(
        select(Inspection)
        .options(joinedload(Inspection.prediction))
        .where(
            Inspection.tenant_id == tenant_id,
            Inspection.asset_id == asset.id,
            Inspection.product_code == product_code,
        )
    ).all()
    hist_scores = [
        float(i.prediction.score)
        for i in inspections
        if i.prediction is not None and i.prediction.score is not None
    ]
    baseline_score = float(np.mean(hist_scores)) if hist_scores else 0.15

    param_analysis: dict[str, dict[str, object]] = {}
    delta_contributions: list[float] = []

    for param, proposed_val in sorted(proposed_parameters.items()):
        if not np.isfinite(proposed_val):
            raise ValueError(f"Simulated value for '{param}' must be finite")
        values = grouped.get(param, [])
        if len(units_by_param.get(param, set())) > 1:
            raise ValueError(
                f"Parameter '{param}' has mixed units in historical logs; simulation blocked"
            )
        if len(values) < 3:
            raise ValueError(
                f"Insufficient historical bounds (< 3 samples) for '{param}'; "
                "out-of-domain extrapolation is blocked"
            )
        arr = np.asarray(values, dtype=np.float64)
        obs_min = float(np.min(arr))
        obs_max = float(np.max(arr))
        obs_med = float(np.median(arr))
        span = max(obs_max - obs_min, 1e-6)
        tol = 0.10 * span
        if proposed_val < obs_min - tol or proposed_val > obs_max + tol:
            raise ValueError(
                f"Simulated value {proposed_val} for '{param}' is outside observed empirical "
                f"operating domain [{obs_min:.4g}, {obs_max:.4g}]; extrapolation is blocked"
            )
        normalized_shift = abs(proposed_val - obs_med) / span
        delta_contributions.append(normalized_shift * 0.25)
        param_analysis[param] = {
            "proposed": proposed_val,
            "observed_median": round(obs_med, 6),
            "observed_min": round(obs_min, 6),
            "observed_max": round(obs_max, 6),
            "normalized_shift": round(float(normalized_shift), 4),
        }

    mean_shift_impact = float(np.mean(delta_contributions)) if delta_contributions else 0.0
    estimated_score = float(np.clip(baseline_score + mean_shift_impact, 0.0, 1.0))
    spread = max(0.05, float(np.std(hist_scores)) if len(hist_scores) > 1 else 0.08)

    inputs: dict[str, object] = {"proposed_parameters": proposed_parameters}
    outputs = {
        "advisory_only": True,
        "historical_baseline_score": round(baseline_score, 6),
        "estimated_deviation_score": round(estimated_score, 6),
        "estimated_interval": [
            round(float(np.clip(estimated_score - spread, 0.0, 1.0)), 6),
            round(float(np.clip(estimated_score + spread, 0.0, 1.0)), 6),
        ],
        "parameter_bounds": param_analysis,
    }
    uncertainty_notice = (
        "Advisory empirical sensitivity projection within observed operating bounds only; "
        "correlation does not establish causality and output is not a machine setpoint."
    )
    return inputs, outputs, uncertainty_notice
