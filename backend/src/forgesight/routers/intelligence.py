"""API endpoints for ForgeSight AI's six differentiating intelligence capabilities."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import cast

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from forgesight.intelligence import (
    build_investigation_analysis,
    build_process_fingerprint_envelope,
    compute_adaptive_cadence_plan,
    compute_degradation_forecast,
    evaluate_what_if_simulation,
)
from forgesight.models import (
    AdaptiveInspectionPlan,
    Asset,
    AuditEvent,
    DatasetVersion,
    Inspection,
    InvestigationPacket,
    ProcessFingerprint,
    QualityForecast,
    QualityMemoryEntry,
    Review,
    SimulationRun,
)
from forgesight.rbac import ensure_tenant_and_rbac
from forgesight.routers.deps import (
    ApprovalsDecideDep,
    IntelligenceReadDep,
    IntelligenceWriteDep,
    SessionDep,
    SimulationsRunDep,
)
from forgesight.schemas import (
    AdaptivePlanApprove,
    AdaptivePlanCreate,
    AdaptivePlanRead,
    InvestigationPacketCreate,
    InvestigationPacketRead,
    ProcessFingerprintCreate,
    ProcessFingerprintRead,
    QualityForecastCreate,
    QualityForecastRead,
    QualityMemoryAdjudicate,
    QualityMemoryCreate,
    QualityMemoryRead,
    SimulationRunCreate,
    SimulationRunRead,
)

router = APIRouter(prefix="/intelligence")


def _fingerprint_read(row: ProcessFingerprint, asset_external_id: str) -> ProcessFingerprintRead:
    return ProcessFingerprintRead(
        id=row.id,
        asset_id=row.asset_id,
        asset_external_id=asset_external_id,
        product_code=row.product_code,
        version=row.version,
        envelope=json.loads(row.envelope_json),
        artifact_sha256=row.artifact_sha256,
        sample_count=row.sample_count,
        status=row.status,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def _forecast_read(row: QualityForecast, asset_external_id: str) -> QualityForecastRead:
    return QualityForecastRead(
        id=row.id,
        asset_id=row.asset_id,
        asset_external_id=asset_external_id,
        product_code=row.product_code,
        horizon_inspections=row.horizon_inspections,
        sample_count=row.sample_count,
        status=row.status,
        slope_per_inspection=row.slope_per_inspection,
        projected_score=row.projected_score,
        uncertainty_lower=row.uncertainty_lower,
        uncertainty_upper=row.uncertainty_upper,
        risk_band=row.risk_band,
        summary=json.loads(row.summary_json),
        epistemic_notice=row.epistemic_notice,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def _investigation_read(row: InvestigationPacket) -> InvestigationPacketRead:
    return InvestigationPacketRead(
        id=row.id,
        inspection_id=row.inspection_id,
        summary=json.loads(row.summary_json),
        candidate_factors=json.loads(row.candidate_factors_json),
        epistemic_notice=row.epistemic_notice,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def _adaptive_plan_read(
    row: AdaptiveInspectionPlan, asset_external_id: str
) -> AdaptivePlanRead:
    return AdaptivePlanRead(
        id=row.id,
        asset_id=row.asset_id,
        asset_external_id=asset_external_id,
        product_code=row.product_code,
        mandatory_floor=row.mandatory_floor,
        recommended_rate=row.recommended_rate,
        rationale=row.rationale,
        evidence=json.loads(row.evidence_json),
        status=row.status,
        proposed_by=row.proposed_by,
        approved_by=row.approved_by,
        created_at=row.created_at,
        decided_at=row.decided_at,
    )


def _simulation_read(row: SimulationRun, asset_external_id: str) -> SimulationRunRead:
    return SimulationRunRead(
        id=row.id,
        asset_id=row.asset_id,
        asset_external_id=asset_external_id,
        product_code=row.product_code,
        scenario_name=row.scenario_name,
        inputs=json.loads(row.inputs_json),
        outputs=json.loads(row.outputs_json),
        uncertainty_notice=row.uncertainty_notice,
        created_by=row.created_by,
        created_at=row.created_at,
    )


@router.get("/fingerprints", response_model=list[ProcessFingerprintRead])
def list_fingerprints(
    request: Request, session: SessionDep, principal: IntelligenceReadDep
) -> list[ProcessFingerprintRead]:
    tenant_id = principal.tenant_id
    asset_map = {
        a.id: a.external_id
        for a in session.scalars(select(Asset).where(Asset.tenant_id == tenant_id)).all()
    }
    filters = [ProcessFingerprint.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(ProcessFingerprint.owner_user_id == principal.user_id)
    rows = session.scalars(
        select(ProcessFingerprint)
        .where(*filters)
        .order_by(ProcessFingerprint.created_at.desc())
    ).all()
    return [_fingerprint_read(r, asset_map.get(r.asset_id, r.asset_id)) for r in rows]


@router.post(
    "/fingerprints",
    response_model=ProcessFingerprintRead,
    status_code=status.HTTP_201_CREATED,
)
def create_fingerprint(
    payload: ProcessFingerprintCreate,
    request: Request,
    session: SessionDep,
    principal: IntelligenceWriteDep,
) -> ProcessFingerprintRead:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    asset = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id, Asset.external_id == payload.asset_external_id
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Registered asset not found")

    envelope, sample_count, digest = build_process_fingerprint_envelope(
        session, tenant_id=tenant_id, asset=asset, product_code=payload.product_code
    )
    fp = ProcessFingerprint(
        tenant_id=tenant_id,
        asset_id=asset.id,
        product_code=payload.product_code,
        version=payload.version,
        envelope_json=json.dumps(envelope, separators=(",", ":")),
        artifact_sha256=digest,
        sample_count=sample_count,
        status="draft",
        owner_user_id=principal.user_id,
        created_by=principal.actor,
    )
    session.add(fp)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="intelligence.fingerprint.created",
                target_id=fp.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Fingerprint version already exists for this asset and product",
        ) from exc
    session.refresh(fp)
    return _fingerprint_read(fp, asset.external_id)


@router.post("/fingerprints/{fingerprint_id}/approve", response_model=ProcessFingerprintRead)
def approve_fingerprint(
    fingerprint_id: str,
    request: Request,
    session: SessionDep,
    principal: ApprovalsDecideDep,
) -> ProcessFingerprintRead:
    tenant_id = principal.tenant_id
    fp = session.scalar(
        select(ProcessFingerprint).where(
            ProcessFingerprint.id == fingerprint_id, ProcessFingerprint.tenant_id == tenant_id
        )
    )
    if fp is None:
        raise HTTPException(status_code=404, detail="Process fingerprint not found")
    if fp.created_by == principal.actor:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Segregation of duties: creator cannot approve their own fingerprint",
        )
    if fp.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot approve fingerprint in state '{fp.status}'",
        )
    fp.status = "approved"
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action="intelligence.fingerprint.approved",
            target_id=fp.id,
        )
    )
    session.commit()
    session.refresh(fp)
    asset = session.get(Asset, fp.asset_id)
    return _fingerprint_read(fp, asset.external_id if asset else fp.asset_id)


@router.get("/forecasts", response_model=list[QualityForecastRead])
def list_forecasts(
    request: Request, session: SessionDep, principal: IntelligenceReadDep
) -> list[QualityForecastRead]:
    tenant_id = principal.tenant_id
    asset_map = {
        a.id: a.external_id
        for a in session.scalars(select(Asset).where(Asset.tenant_id == tenant_id)).all()
    }
    filters = [QualityForecast.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(QualityForecast.owner_user_id == principal.user_id)
    rows = session.scalars(
        select(QualityForecast)
        .where(*filters)
        .order_by(QualityForecast.created_at.desc())
    ).all()
    return [_forecast_read(r, asset_map.get(r.asset_id, r.asset_id)) for r in rows]


@router.post("/forecasts", response_model=QualityForecastRead, status_code=status.HTTP_201_CREATED)
def create_forecast(
    payload: QualityForecastCreate,
    request: Request,
    session: SessionDep,
    principal: IntelligenceWriteDep,
) -> QualityForecastRead:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    asset = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id, Asset.external_id == payload.asset_external_id
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Registered asset not found")

    result = compute_degradation_forecast(
        session,
        tenant_id=tenant_id,
        asset=asset,
        product_code=payload.product_code,
        horizon_inspections=payload.horizon_inspections,
    )
    forecast = QualityForecast(
        tenant_id=tenant_id,
        asset_id=asset.id,
        product_code=payload.product_code,
        horizon_inspections=payload.horizon_inspections,
        sample_count=cast(int, result["sample_count"]),
        status=str(result["status"]),
        slope_per_inspection=cast(float | None, result["slope_per_inspection"]),
        projected_score=cast(float | None, result["projected_score"]),
        uncertainty_lower=cast(float | None, result["uncertainty_lower"]),
        uncertainty_upper=cast(float | None, result["uncertainty_upper"]),
        risk_band=str(result["risk_band"]),
        summary_json=json.dumps(result["summary"], separators=(",", ":")),
        epistemic_notice=str(result["epistemic_notice"]),
        owner_user_id=principal.user_id,
        created_by=principal.actor,
    )
    session.add(forecast)
    session.flush()
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action=f"intelligence.forecast.{forecast.status}",
            target_id=forecast.id,
        )
    )
    session.commit()
    session.refresh(forecast)
    return _forecast_read(forecast, asset.external_id)


@router.get("/investigations", response_model=list[InvestigationPacketRead])
def list_investigations(
    request: Request, session: SessionDep, principal: IntelligenceReadDep
) -> list[InvestigationPacketRead]:
    tenant_id = principal.tenant_id
    filters = [InvestigationPacket.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(InvestigationPacket.owner_user_id == principal.user_id)
    rows = session.scalars(
        select(InvestigationPacket)
        .where(*filters)
        .order_by(InvestigationPacket.created_at.desc())
    ).all()
    return [_investigation_read(r) for r in rows]


@router.post(
    "/investigations",
    response_model=InvestigationPacketRead,
    status_code=status.HTTP_201_CREATED,
)
def create_investigation(
    payload: InvestigationPacketCreate,
    request: Request,
    session: SessionDep,
    principal: IntelligenceWriteDep,
) -> InvestigationPacketRead:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    insp_filters = [Inspection.id == payload.inspection_id, Inspection.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        insp_filters.append(Inspection.owner_user_id == principal.user_id)
    inspection = session.scalar(
        select(Inspection)
        .options(joinedload(Inspection.prediction))
        .where(*insp_filters)
    )
    if inspection is None:
        raise HTTPException(status_code=404, detail="Inspection not found")

    summary, candidates, epistemic_notice = build_investigation_analysis(
        session, tenant_id=tenant_id, inspection=inspection
    )
    packet = InvestigationPacket(
        tenant_id=tenant_id,
        inspection_id=inspection.id,
        summary_json=json.dumps(summary, separators=(",", ":")),
        candidate_factors_json=json.dumps(candidates, separators=(",", ":")),
        epistemic_notice=epistemic_notice,
        owner_user_id=principal.user_id,
        created_by=principal.actor,
    )
    session.add(packet)
    session.flush()
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action="intelligence.investigation.created",
            target_id=packet.id,
        )
    )
    session.commit()
    session.refresh(packet)
    return _investigation_read(packet)


@router.get("/adaptive-plans", response_model=list[AdaptivePlanRead])
def list_adaptive_plans(
    request: Request, session: SessionDep, principal: IntelligenceReadDep
) -> list[AdaptivePlanRead]:
    tenant_id = principal.tenant_id
    asset_map = {
        a.id: a.external_id
        for a in session.scalars(select(Asset).where(Asset.tenant_id == tenant_id)).all()
    }
    filters = [AdaptiveInspectionPlan.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(AdaptiveInspectionPlan.owner_user_id == principal.user_id)
    rows = session.scalars(
        select(AdaptiveInspectionPlan)
        .where(*filters)
        .order_by(AdaptiveInspectionPlan.created_at.desc())
    ).all()
    return [_adaptive_plan_read(r, asset_map.get(r.asset_id, r.asset_id)) for r in rows]


@router.post(
    "/adaptive-plans",
    response_model=AdaptivePlanRead,
    status_code=status.HTTP_201_CREATED,
)
def create_adaptive_plan(
    payload: AdaptivePlanCreate,
    request: Request,
    session: SessionDep,
    principal: IntelligenceWriteDep,
) -> AdaptivePlanRead:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    asset = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id, Asset.external_id == payload.asset_external_id
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Registered asset not found")

    computed = compute_adaptive_cadence_plan(
        session,
        tenant_id=tenant_id,
        asset=asset,
        product_code=payload.product_code,
        mandatory_floor=payload.mandatory_floor,
    )
    plan = AdaptiveInspectionPlan(
        tenant_id=tenant_id,
        asset_id=asset.id,
        product_code=payload.product_code,
        mandatory_floor=cast(float, computed["mandatory_floor"]),
        recommended_rate=cast(float, computed["recommended_rate"]),
        rationale=str(computed["rationale"]),
        evidence_json=json.dumps(computed["evidence"], separators=(",", ":")),
        status="proposed",
        owner_user_id=principal.user_id,
        proposed_by=principal.actor,
    )
    session.add(plan)
    session.flush()
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action="intelligence.adaptive_plan.proposed",
            target_id=plan.id,
        )
    )
    session.commit()
    session.refresh(plan)
    return _adaptive_plan_read(plan, asset.external_id)


@router.post("/adaptive-plans/{plan_id}/approve", response_model=AdaptivePlanRead)
def approve_adaptive_plan(
    plan_id: str,
    payload: AdaptivePlanApprove,
    request: Request,
    session: SessionDep,
    principal: ApprovalsDecideDep,
) -> AdaptivePlanRead:
    tenant_id = principal.tenant_id
    plan = session.scalar(
        select(AdaptiveInspectionPlan).where(
            AdaptiveInspectionPlan.id == plan_id,
            AdaptiveInspectionPlan.tenant_id == tenant_id,
        )
    )
    if plan is None:
        raise HTTPException(status_code=404, detail="Adaptive inspection plan not found")
    if plan.proposed_by == principal.actor:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Segregation of duties: proposer cannot approve their own inspection plan",
        )
    if plan.status != "proposed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Plan already finalized with status '{plan.status}'",
        )
    plan.status = payload.decision
    plan.approved_by = principal.actor
    plan.decided_at = datetime.now(UTC)
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action=f"intelligence.adaptive_plan.{payload.decision}",
            target_id=plan.id,
        )
    )
    session.commit()
    session.refresh(plan)
    asset = session.get(Asset, plan.asset_id)
    return _adaptive_plan_read(plan, asset.external_id if asset else plan.asset_id)


@router.get("/quality-memory", response_model=list[QualityMemoryRead])
def list_quality_memory(
    request: Request,
    session: SessionDep,
    principal: IntelligenceReadDep,
    defect_category: str | None = Query(default=None),
    adjudication_status: str | None = Query(default=None),
) -> list[QualityMemoryEntry]:
    tenant_id = principal.tenant_id
    query = select(QualityMemoryEntry).where(QualityMemoryEntry.tenant_id == tenant_id)
    if not principal.has_tenant_oversight:
        query = query.join(Inspection, Inspection.id == QualityMemoryEntry.inspection_id).where(
            Inspection.owner_user_id == principal.user_id
        )
    if defect_category is not None:
        query = query.where(QualityMemoryEntry.defect_category == defect_category)
    if adjudication_status is not None:
        query = query.where(QualityMemoryEntry.adjudication_status == adjudication_status)
    return list(session.scalars(query.order_by(QualityMemoryEntry.created_at.desc())))


@router.post(
    "/quality-memory",
    response_model=QualityMemoryRead,
    status_code=status.HTTP_201_CREATED,
)
def create_quality_memory_entry(
    payload: QualityMemoryCreate,
    request: Request,
    session: SessionDep,
    principal: IntelligenceWriteDep,
) -> QualityMemoryEntry:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    inspection = session.scalar(
        select(Inspection).where(
            Inspection.id == payload.inspection_id, Inspection.tenant_id == tenant_id
        )
    )
    if inspection is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    review = session.scalar(
        select(Review).where(
            Review.id == payload.review_id, Review.inspection_id == inspection.id
        )
    )
    if review is None:
        raise HTTPException(
            status_code=404, detail="Human review not found for this inspection"
        )

    entry = QualityMemoryEntry(
        tenant_id=tenant_id,
        inspection_id=inspection.id,
        review_id=review.id,
        defect_category=payload.defect_category,
        adjudication_status="pending",
        notes=payload.notes,
    )
    session.add(entry)
    session.flush()
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action="intelligence.quality_memory.created",
            target_id=entry.id,
        )
    )
    session.commit()
    session.refresh(entry)
    return entry


@router.post("/quality-memory/{entry_id}/adjudicate", response_model=QualityMemoryRead)
def adjudicate_quality_memory_entry(
    entry_id: str,
    payload: QualityMemoryAdjudicate,
    request: Request,
    session: SessionDep,
    principal: IntelligenceWriteDep,
) -> QualityMemoryEntry:
    tenant_id = principal.tenant_id
    entry = session.scalar(
        select(QualityMemoryEntry).where(
            QualityMemoryEntry.id == entry_id, QualityMemoryEntry.tenant_id == tenant_id
        )
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="Quality memory entry not found")
    if payload.adjudication_status == "promoted":
        if payload.promoted_dataset_version_id is None:
            raise HTTPException(
                status_code=422,
                detail="promoted_dataset_version_id is required when promoting quality memory",
            )
        ds_ver = session.scalar(
            select(DatasetVersion).where(
                DatasetVersion.id == payload.promoted_dataset_version_id,
                DatasetVersion.tenant_id == tenant_id,
            )
        )
        if ds_ver is None:
            raise HTTPException(status_code=404, detail="Target dataset version not found")
        entry.promoted_dataset_version_id = ds_ver.id

    entry.adjudication_status = payload.adjudication_status
    entry.adjudicated_by = principal.actor
    entry.notes = payload.notes
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action=f"intelligence.quality_memory.{payload.adjudication_status}",
            target_id=entry.id,
        )
    )
    session.commit()
    session.refresh(entry)
    return entry


@router.get("/simulations", response_model=list[SimulationRunRead])
def list_simulations(
    request: Request, session: SessionDep, principal: IntelligenceReadDep
) -> list[SimulationRunRead]:
    tenant_id = principal.tenant_id
    asset_map = {
        a.id: a.external_id
        for a in session.scalars(select(Asset).where(Asset.tenant_id == tenant_id)).all()
    }
    filters = [SimulationRun.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(SimulationRun.owner_user_id == principal.user_id)
    rows = session.scalars(
        select(SimulationRun)
        .where(*filters)
        .order_by(SimulationRun.created_at.desc())
    ).all()
    return [_simulation_read(r, asset_map.get(r.asset_id, r.asset_id)) for r in rows]


@router.post(
    "/simulations",
    response_model=SimulationRunRead,
    status_code=status.HTTP_201_CREATED,
)
def run_simulation(
    payload: SimulationRunCreate,
    request: Request,
    session: SessionDep,
    principal: SimulationsRunDep,
) -> SimulationRunRead:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    asset = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id, Asset.external_id == payload.asset_external_id
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Registered asset not found")

    try:
        inputs, outputs, notice = evaluate_what_if_simulation(
            session,
            tenant_id=tenant_id,
            asset=asset,
            product_code=payload.product_code,
            proposed_parameters=payload.proposed_parameters,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    sim = SimulationRun(
        tenant_id=tenant_id,
        asset_id=asset.id,
        product_code=payload.product_code,
        scenario_name=payload.scenario_name,
        inputs_json=json.dumps(inputs, separators=(",", ":")),
        outputs_json=json.dumps(outputs, separators=(",", ":")),
        uncertainty_notice=notice,
        owner_user_id=principal.user_id,
        created_by=principal.actor,
    )
    session.add(sim)
    session.flush()
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action="intelligence.simulation.executed",
            target_id=sim.id,
        )
    )
    session.commit()
    session.refresh(sim)
    return _simulation_read(sim, asset.external_id)
