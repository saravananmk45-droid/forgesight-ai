"""Dataset provenance, AI model registry, lifecycle state machine, and SoD approvals."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from forgesight.models import (
    AIModel,
    Approval,
    Asset,
    AuditEvent,
    Dataset,
    DatasetVersion,
    ModelVersion,
)
from forgesight.rbac import ensure_tenant_and_rbac
from forgesight.routers.deps import (
    ApprovalsDecideDep,
    ApprovalsReadDep,
    ApprovalsRequestDep,
    DatasetsReadDep,
    DatasetsWriteDep,
    ModelsLifecycleDep,
    ModelsReadDep,
    ModelsWriteDep,
    SessionDep,
)
from forgesight.schemas import (
    AIModelCreate,
    AIModelRead,
    ApprovalCreate,
    ApprovalDecide,
    ApprovalRead,
    DatasetCreate,
    DatasetRead,
    DatasetVersionCreate,
    DatasetVersionRead,
    ModelVersionCreate,
    ModelVersionRead,
    ModelVersionTransition,
)

router = APIRouter()

_MODEL_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"evaluated", "rejected"},
    "evaluated": {"approved", "rejected"},
    "approved": {"deployed", "retired", "rejected"},
    "deployed": {"retired"},
    "retired": set(),
    "rejected": set(),
}


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _dataset_version_read(row: DatasetVersion) -> DatasetVersionRead:
    split_counts = json.loads(row.split_counts_json) if row.split_counts_json else {}
    return DatasetVersionRead(
        id=row.id,
        dataset_id=row.dataset_id,
        version=row.version,
        source_url=row.source_url,
        license_id=row.license_id,
        rights_reference=row.rights_reference,
        rights_reviewed=row.rights_reviewed,
        acquisition_date=row.acquisition_date,
        manifest_sha256=row.manifest_sha256,
        manifest_path=row.manifest_path,
        image_count=row.image_count,
        normal_count=row.normal_count,
        anomaly_count=row.anomaly_count,
        split_counts=split_counts,
        status=row.status,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def _model_version_read(row: ModelVersion) -> ModelVersionRead:
    metrics = json.loads(row.metrics_json) if row.metrics_json else {}
    return ModelVersionRead(
        id=row.id,
        ai_model_id=row.ai_model_id,
        dataset_version_id=row.dataset_version_id,
        version=row.version,
        artifact_path=row.artifact_path,
        artifact_sha256=row.artifact_sha256,
        preprocessing_version=row.preprocessing_version,
        threshold=row.threshold,
        metrics=metrics,
        intended_use=row.intended_use,
        limitations=row.limitations,
        status=row.status,
        created_by=row.created_by,
        created_at=row.created_at,
    )


@router.get("/model")
def model_status(request: Request, principal: ModelsReadDep) -> dict[str, object]:
    metadata = request.app.state.model.metadata()
    if metadata is None:
        return {
            "available": False,
            "status": "not_configured",
            "intended_use": "No model is active; observations remain not evaluated.",
        }
    return {"available": True, "status": "advisory_only", "metadata": metadata}


@router.get("/datasets", response_model=list[DatasetRead])
def list_datasets(
    request: Request, session: SessionDep, principal: DatasetsReadDep
) -> list[Dataset]:
    tenant_id = principal.tenant_id
    filters = [Dataset.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(Dataset.owner_user_id == principal.user_id)
    return list(session.scalars(select(Dataset).where(*filters).order_by(Dataset.name.asc())))


@router.post("/datasets", response_model=DatasetRead, status_code=status.HTTP_201_CREATED)
def create_dataset(
    payload: DatasetCreate, request: Request, session: SessionDep, principal: DatasetsWriteDep
) -> Dataset:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    dataset = Dataset(
        tenant_id=tenant_id,
        name=payload.name,
        domain_stage=payload.domain_stage,
        description=payload.description,
        owner_user_id=principal.user_id,
        created_by=principal.actor,
    )
    session.add(dataset)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="dataset.created",
                target_id=dataset.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A dataset with this name already exists in the tenant",
        ) from exc
    session.refresh(dataset)
    return dataset


@router.get("/datasets/{dataset_id}/versions", response_model=list[DatasetVersionRead])
def list_dataset_versions(
    dataset_id: str, request: Request, session: SessionDep, principal: DatasetsReadDep
) -> list[DatasetVersionRead]:
    tenant_id = principal.tenant_id
    ds_filters = [Dataset.id == dataset_id, Dataset.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        ds_filters.append(Dataset.owner_user_id == principal.user_id)
    dataset = session.scalar(select(Dataset).where(*ds_filters))
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    rows = session.scalars(
        select(DatasetVersion)
        .where(DatasetVersion.tenant_id == tenant_id, DatasetVersion.dataset_id == dataset.id)
        .order_by(DatasetVersion.created_at.desc())
    ).all()
    return [_dataset_version_read(row) for row in rows]


@router.post(
    "/datasets/{dataset_id}/versions",
    response_model=DatasetVersionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_dataset_version(
    dataset_id: str,
    payload: DatasetVersionCreate,
    request: Request,
    session: SessionDep,
    principal: DatasetsWriteDep,
) -> DatasetVersionRead:
    tenant_id = principal.tenant_id
    ds_filters = [Dataset.id == dataset_id, Dataset.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        ds_filters.append(Dataset.owner_user_id == principal.user_id)
    dataset = session.scalar(select(Dataset).where(*ds_filters))
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    if not payload.rights_reviewed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "License and rights review must be confirmed before registering a dataset version"
            ),
        )
    if payload.normal_count + payload.anomaly_count > payload.image_count:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="normal_count + anomaly_count cannot exceed image_count",
        )

    version = DatasetVersion(
        tenant_id=tenant_id,
        dataset_id=dataset.id,
        version=payload.version,
        source_url=payload.source_url,
        license_id=payload.license_id,
        rights_reference=payload.rights_reference,
        rights_reviewed=payload.rights_reviewed,
        acquisition_date=payload.acquisition_date,
        manifest_sha256=payload.manifest_sha256,
        manifest_path=payload.manifest_path,
        image_count=payload.image_count,
        normal_count=payload.normal_count,
        anomaly_count=payload.anomaly_count,
        split_counts_json=json.dumps(payload.split_counts, separators=(",", ":")),
        status=payload.status,
        created_by=principal.actor,
    )
    session.add(version)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="dataset.version.created",
                target_id=version.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dataset version already exists",
        ) from exc
    session.refresh(version)
    return _dataset_version_read(version)


@router.get("/models", response_model=list[AIModelRead])
def list_models(
    request: Request, session: SessionDep, principal: ModelsReadDep
) -> list[AIModel]:
    tenant_id = principal.tenant_id
    filters = [AIModel.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(AIModel.owner_user_id == principal.user_id)
    return list(session.scalars(select(AIModel).where(*filters).order_by(AIModel.name.asc())))


@router.post("/models", response_model=AIModelRead, status_code=status.HTTP_201_CREATED)
def create_model(
    payload: AIModelCreate, request: Request, session: SessionDep, principal: ModelsWriteDep
) -> AIModel:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    asset_id: str | None = None
    if payload.asset_external_id is not None:
        asset = session.scalar(
            select(Asset).where(
                Asset.tenant_id == tenant_id, Asset.external_id == payload.asset_external_id
            )
        )
        if asset is None:
            raise HTTPException(status_code=404, detail="Scoped asset not found")
        asset_id = asset.id

    ai_model = AIModel(
        tenant_id=tenant_id,
        name=payload.name,
        task_type=payload.task_type,
        asset_id=asset_id,
        product_code=payload.product_code,
        description=payload.description,
        owner_user_id=principal.user_id,
        created_by=principal.actor,
    )
    session.add(ai_model)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="ai_model.created",
                target_id=ai_model.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An AI model with this name already exists in the tenant",
        ) from exc
    session.refresh(ai_model)
    return ai_model


@router.get("/models/{model_id}/versions", response_model=list[ModelVersionRead])
def list_model_versions(
    model_id: str, request: Request, session: SessionDep, principal: ModelsReadDep
) -> list[ModelVersionRead]:
    tenant_id = principal.tenant_id
    model_filters = [AIModel.id == model_id, AIModel.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        model_filters.append(AIModel.owner_user_id == principal.user_id)
    ai_model = session.scalar(select(AIModel).where(*model_filters))
    if ai_model is None:
        raise HTTPException(status_code=404, detail="AI model not found")
    rows = session.scalars(
        select(ModelVersion)
        .where(ModelVersion.tenant_id == tenant_id, ModelVersion.ai_model_id == ai_model.id)
        .order_by(ModelVersion.created_at.desc())
    ).all()
    return [_model_version_read(row) for row in rows]


@router.post(
    "/models/{model_id}/versions",
    response_model=ModelVersionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_model_version(
    model_id: str,
    payload: ModelVersionCreate,
    request: Request,
    session: SessionDep,
    principal: ModelsWriteDep,
) -> ModelVersionRead:
    tenant_id = principal.tenant_id
    model_filters = [AIModel.id == model_id, AIModel.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        model_filters.append(AIModel.owner_user_id == principal.user_id)
    ai_model = session.scalar(select(AIModel).where(*model_filters))
    if ai_model is None:
        raise HTTPException(status_code=404, detail="AI model not found")
    if payload.dataset_version_id is not None:
        ds_version = session.scalar(
            select(DatasetVersion).where(
                DatasetVersion.id == payload.dataset_version_id,
                DatasetVersion.tenant_id == tenant_id,
            )
        )
        if ds_version is None:
            raise HTTPException(status_code=404, detail="Dataset version not found")
        if not ds_version.rights_reviewed:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Referenced dataset version has not completed rights review",
            )

    version = ModelVersion(
        tenant_id=tenant_id,
        ai_model_id=ai_model.id,
        dataset_version_id=payload.dataset_version_id,
        version=payload.version,
        artifact_path=payload.artifact_path,
        artifact_sha256=payload.artifact_sha256,
        preprocessing_version=payload.preprocessing_version,
        threshold=payload.threshold,
        metrics_json=json.dumps(payload.metrics, separators=(",", ":")),
        intended_use=payload.intended_use,
        limitations=payload.limitations,
        status="draft",
        created_by=principal.actor,
    )
    session.add(version)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="model_version.created",
                target_id=version.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Model version already exists for this AI model",
        ) from exc
    session.refresh(version)
    return _model_version_read(version)


def _validate_model_approval(
    session: SessionDep,
    tenant_id: str,
    version: ModelVersion,
    approval_id: str | None,
) -> Approval:
    now = datetime.now(UTC)
    if approval_id is not None:
        approval = session.scalar(
            select(Approval).where(
                Approval.id == approval_id,
                Approval.tenant_id == tenant_id,
            )
        )
        if approval is None:
            raise HTTPException(status_code=404, detail="Approval record not found")
    else:
        approval = session.scalar(
            select(Approval)
            .where(
                Approval.tenant_id == tenant_id,
                Approval.target_type == "model_version",
                Approval.target_id == version.id,
                Approval.decision == "approved",
            )
            .order_by(Approval.decided_at.desc())
            .limit(1)
        )
        if approval is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An approved governance approval matching the artifact hash is required",
            )

    if approval.target_type != "model_version" or approval.target_id != version.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval record does not target this model version",
        )
    if approval.decision != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval record status is '{approval.decision}', not 'approved'",
        )
    if approval.artifact_sha256 != version.artifact_sha256:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval artifact_sha256 does not match this model version",
        )
    if approval.expires_at is not None and _as_utc(approval.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval record has expired",
        )
    return approval


@router.post(
    "/models/{model_id}/versions/{version_id}/transition",
    response_model=ModelVersionRead,
)
def transition_model_version(
    model_id: str,
    version_id: str,
    payload: ModelVersionTransition,
    request: Request,
    session: SessionDep,
    principal: ModelsLifecycleDep,
) -> ModelVersionRead:
    tenant_id = principal.tenant_id
    version = session.scalar(
        select(ModelVersion).where(
            ModelVersion.id == version_id,
            ModelVersion.ai_model_id == model_id,
            ModelVersion.tenant_id == tenant_id,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Model version not found")

    if payload.target_status == "evaluated" and "models:write" not in principal.permissions:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission 'models:write' is required to mark a model version evaluated",
        )
    if payload.target_status in {"approved", "deployed", "retired"} and (
        "models:approve" not in principal.permissions
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission 'models:approve' is required for this lifecycle transition",
        )

    allowed = _MODEL_TRANSITIONS.get(version.status, set())
    if payload.target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot transition model version from '{version.status}' to "
                f"'{payload.target_status}'"
            ),
        )

    if payload.target_status == "approved":
        if payload.approval_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="approval_id is required to transition a model version to approved",
            )
        _validate_model_approval(session, tenant_id, version, payload.approval_id)
    elif payload.target_status == "deployed":
        _validate_model_approval(session, tenant_id, version, payload.approval_id)

    version.status = payload.target_status
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action=f"model_version.transition.{payload.target_status}",
            target_id=version.id,
        )
    )
    session.commit()
    session.refresh(version)
    return _model_version_read(version)


@router.get("/approvals", response_model=list[ApprovalRead])
def list_approvals(
    request: Request,
    session: SessionDep,
    principal: ApprovalsReadDep,
    decision: str | None = Query(default=None),
    target_type: str | None = Query(default=None),
) -> list[Approval]:
    tenant_id = principal.tenant_id
    query = select(Approval).where(Approval.tenant_id == tenant_id)
    if decision is not None:
        query = query.where(Approval.decision == decision)
    if target_type is not None:
        query = query.where(Approval.target_type == target_type)
    return list(session.scalars(query.order_by(Approval.created_at.desc())))


@router.post("/approvals", response_model=ApprovalRead, status_code=status.HTTP_201_CREATED)
def create_approval(
    payload: ApprovalCreate,
    request: Request,
    session: SessionDep,
    principal: ApprovalsRequestDep,
) -> Approval:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    expires_at = _as_utc(payload.expires_at) if payload.expires_at else None
    if expires_at is not None and expires_at <= datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="expires_at must be in the future",
        )
    approval = Approval(
        tenant_id=tenant_id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        artifact_sha256=payload.artifact_sha256,
        scope_summary=payload.scope_summary,
        reason=payload.reason,
        requested_by=principal.actor,
        decision="pending",
        expires_at=expires_at,
    )
    session.add(approval)
    session.flush()
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action="approval.requested",
            target_id=approval.id,
        )
    )
    session.commit()
    session.refresh(approval)
    return approval


@router.post("/approvals/{approval_id}/decide", response_model=ApprovalRead)
def decide_approval(
    approval_id: str,
    payload: ApprovalDecide,
    request: Request,
    session: SessionDep,
    principal: ApprovalsDecideDep,
) -> Approval:
    tenant_id = principal.tenant_id
    approval = session.scalar(
        select(Approval).where(Approval.id == approval_id, Approval.tenant_id == tenant_id)
    )
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found")

    if approval.requested_by == principal.actor:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Segregation of duties violation: requester cannot decide their own approval",
        )

    if payload.decision == "invalidated":
        if approval.decision not in {"pending", "approved"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot invalidate approval in state '{approval.decision}'",
            )
    elif approval.decision != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval request has already been decided ('{approval.decision}')",
        )

    if payload.artifact_sha256 != approval.artifact_sha256:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Artifact hash mismatch; create a new approval request for the current artifact",
        )
    if (
        payload.decision == "approved"
        and approval.expires_at is not None
        and _as_utc(approval.expires_at) <= datetime.now(UTC)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval request has expired and can no longer be approved",
        )

    approval.decision = payload.decision
    approval.approver_actor = principal.actor
    approval.decision_reason = payload.decision_reason
    approval.decided_at = datetime.now(UTC)
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action=f"approval.{payload.decision}",
            target_id=approval.id,
        )
    )
    session.commit()
    session.refresh(approval)
    return approval
