"""Inspection ingestion, query, image retrieval, and human disposition reviews."""

from __future__ import annotations

import hashlib
import json
import logging
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from sqlalchemy import Select, asc, desc, func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from forgesight.config import Settings
from forgesight.ml.baseline import BaselineModel
from forgesight.models import (
    AIModel,
    Asset,
    AuditEvent,
    GeminiAnalysis,
    Inspection,
    MediaArtifact,
    ModelVersion,
    Prediction,
    ProcessMeasurement,
    Review,
)
from forgesight.routers.deps import (
    InspectionsReadDep,
    InspectionsWriteDep,
    ReviewsWriteDep,
    SessionDep,
)
from forgesight.schemas import (
    GeminiAnalysisRead,
    InspectionRead,
    InspectionSummaryRead,
    MediaArtifactRead,
    PredictionRead,
    ReviewCreate,
    ReviewRead,
)
from forgesight.security import AuthPrincipal
from forgesight.services.alert_engine import ZONE_WS_MANAGER, trigger_emergency_alert_sync
from forgesight.services.gemini_service import analyze_multimodal_evidence
from forgesight.services.video_processor import (
    probe_and_extract_keyframes,
    validate_video_container,
)

router = APIRouter()
logger = logging.getLogger(__name__)


def _inspection_response(inspection: Inspection) -> InspectionRead:
    asset_external_id = inspection.asset.external_id
    prediction = None
    if inspection.prediction:
        row = inspection.prediction
        evidence = json.loads(row.evidence_json) if row.evidence_json else []
        prediction = PredictionRead(
            status=row.status,
            model_version=None if row.model_version == "none" else row.model_version,
            artifact_sha256=row.artifact_sha256,
            dataset_manifest_sha256=row.dataset_manifest_sha256,
            score=row.score,
            threshold=row.threshold,
            evidence=evidence,
            limitation=(
                "Advisory research baseline; not a defect determination, quality disposition, "
                "or proof of conformity."
                if row.status not in {"not_evaluated", "inference_error"}
                else (
                    "Inference failed; this observation was not evaluated. "
                    "Follow the approved inspection plan."
                    if row.status == "inference_error"
                    else "No compatible model is active; this observation was not evaluated. "
                    "Follow the approved inspection plan."
                )
            ),
            latency_ms=row.latency_ms,
        )
    return InspectionRead(
        id=inspection.id,
        source_id=inspection.source_id,
        asset_id=inspection.asset_id,
        asset_external_id=asset_external_id,
        product_code=inspection.product_code,
        batch_id=inspection.batch_id,
        image_sha256=inspection.image_sha256,
        image_width=inspection.image_width,
        image_height=inspection.image_height,
        status=inspection.status,
        created_at=inspection.created_at,
        prediction=prediction,
    )


def _inspection_query(
    _session: Session,
    tenant_id: str,
    inspection_id: str | None = None,
    principal: AuthPrincipal | None = None,
) -> Select[Inspection]:
    query = (
        select(Inspection)
        .options(joinedload(Inspection.asset), joinedload(Inspection.prediction))
        .where(Inspection.tenant_id == tenant_id)
    )
    if principal is not None and not principal.has_tenant_oversight:
        query = query.where(Inspection.owner_user_id == principal.user_id)
    if inspection_id is not None:
        query = query.where(Inspection.id == inspection_id)
    return query


@router.post(
    "/inspections",
    response_model=InspectionRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {
            "model": InspectionRead,
            "description": "Exact source-event replay returns the stored inspection",
        },
        404: {"description": "Registered asset was not found"},
        409: {"description": "Source observation identity conflicts with an existing inspection"},
        413: {"description": "Image is empty or exceeds the configured size limit"},
        503: {"description": "Transient persistence failure; retry with the same source identity"},
    },
)
async def create_inspection(
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    session: SessionDep,
    principal: InspectionsWriteDep,
    asset_external_id: Annotated[str, Form(min_length=1, max_length=100)],
    source_id: Annotated[str, Form(min_length=1, max_length=200)],
    product_code: Annotated[str, Form(min_length=1, max_length=100)],
    batch_id: Annotated[str, Form(min_length=1, max_length=100)],
    image: Annotated[UploadFile, File()],
) -> InspectionRead:
    settings: Settings = request.app.state.settings
    tenant_id = principal.tenant_id
    asset = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id, Asset.external_id == asset_external_id
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Registered asset not found")
    content = await image.read(settings.max_image_bytes + 1)
    if not content or len(content) > settings.max_image_bytes:
        raise HTTPException(
            status_code=413, detail="Image is empty or exceeds the configured size limit"
        )
    try:
        with Image.open(BytesIO(content)) as opened:
            opened.verify()
        with Image.open(BytesIO(content)) as opened:
            image_format = (opened.format or "").upper()
            width, height = opened.size
            if width < 1 or height < 1 or width * height > 20_000_000:
                raise HTTPException(
                    status_code=413, detail="Image dimensions are outside the supported limit"
                )
    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise HTTPException(
            status_code=422, detail="Upload is not a valid supported image"
        ) from exc
    extension_by_format = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "BMP": ".bmp"}
    extension = extension_by_format.get(image_format)
    if extension is None:
        raise HTTPException(
            status_code=415, detail="Supported image formats are JPEG, PNG, WebP, and BMP"
        )

    inspection_id = str(uuid4())
    digest = hashlib.sha256(content).hexdigest()
    existing = session.scalar(
        select(Inspection)
        .options(joinedload(Inspection.asset), joinedload(Inspection.prediction))
        .where(
            Inspection.tenant_id == tenant_id,
            Inspection.asset_id == asset.id,
            Inspection.source_id == source_id,
        )
    )
    if existing is not None:
        if (
            not principal.has_tenant_oversight
            and existing.owner_user_id != principal.user_id
        ):
            raise HTTPException(
                status_code=409,
                detail="Source observation ID conflicts with another account record",
            )
        if (
            existing.image_sha256 != digest
            or existing.product_code != product_code
            or existing.batch_id != batch_id
        ):
            raise HTTPException(
                status_code=409,
                detail="Source observation ID was already used with different content",
            )
        response.status_code = status.HTTP_200_OK
        return _inspection_response(existing)
    relative_path = (
        Path("tenants") / tenant_id / "inspections" / f"{inspection_id}{extension}"
    )
    storage_root = settings.storage_path.resolve()
    absolute_path = (storage_root / relative_path).resolve()
    if storage_root not in absolute_path.parents:
        raise HTTPException(status_code=400, detail="Invalid storage path")
    absolute_path.parent.mkdir(parents=True, exist_ok=True)
    absolute_path.write_bytes(content)

    inspection = Inspection(
        id=inspection_id,
        tenant_id=tenant_id,
        asset_id=asset.id,
        source_id=source_id,
        product_code=product_code,
        batch_id=batch_id,
        image_key=relative_path.as_posix(),
        image_sha256=digest,
        image_width=width,
        image_height=height,
        owner_user_id=principal.user_id,
        status="not_evaluated",
    )
    active_model = request.app.state.model
    metadata = active_model.metadata()
    deployed_mv = session.scalar(
        select(ModelVersion)
        .join(AIModel, AIModel.id == ModelVersion.ai_model_id)
        .where(
            ModelVersion.tenant_id == tenant_id,
            ModelVersion.status == "deployed",
            AIModel.tenant_id == tenant_id,
            or_(AIModel.asset_id == asset.id, AIModel.asset_id.is_(None)),
            or_(AIModel.product_code == product_code, AIModel.product_code.is_(None)),
        )
        .order_by(ModelVersion.created_at.desc())
        .limit(1)
    )
    if metadata is None and deployed_mv is not None:
        candidate_path = Path(deployed_mv.artifact_path)
        if candidate_path.is_file():
            candidate = BaselineModel(candidate_path)
            candidate_meta = candidate.metadata()
            if (
                candidate_meta is not None
                and candidate_meta.get("artifact_sha256") == deployed_mv.artifact_sha256
            ):
                active_model = candidate
                metadata = candidate_meta

    deployed_mv_id: str | None = None
    if (
        deployed_mv is not None
        and metadata is not None
        and metadata.get("artifact_sha256") == deployed_mv.artifact_sha256
    ):
        deployed_mv_id = deployed_mv.id

    inference_error = False
    try:
        result = active_model.infer(
            absolute_path, product_code=product_code, asset_external_id=asset_external_id
        )
    except Exception:
        logger.exception("Inference failed; observation remains not evaluated")
        result = None
        inference_error = True
    if result is None:
        row_status = "inference_error" if inference_error else "not_evaluated"
        inspection.status = row_status
        model_version = metadata.get("model_version") if metadata else None
        prediction = Prediction(
            inspection_id=inspection_id,
            model_version_id=deployed_mv_id,
            model_version=str(model_version or "none"),
            status=row_status,
        )
    else:
        inspection.status = result.status
        prediction = Prediction(
            inspection_id=inspection_id,
            model_version_id=deployed_mv_id,
            model_version=result.model_version,
            artifact_sha256=str(metadata["artifact_sha256"])
            if metadata and isinstance(metadata.get("artifact_sha256"), str)
            else None,
            dataset_manifest_sha256=str(metadata["training_manifest_sha256"])
            if metadata and isinstance(metadata.get("training_manifest_sha256"), str)
            else None,
            status=result.status,
            score=result.score,
            threshold=result.threshold,
            evidence_json=json.dumps(result.evidence, separators=(",", ":")),
            latency_ms=result.latency_ms,
        )
    try:
        session.add(inspection)
        session.flush()
        session.add(prediction)
        session.add(
            MediaArtifact(
                tenant_id=tenant_id,
                inspection_id=inspection_id,
                artifact_type="raw_image",
                storage_rel_path=relative_path.as_posix(),
                mime_type=f"image/{image_format.lower()}",
                byte_size=len(content),
                sha256=digest,
                width_px=width,
                height_px=height,
            )
        )
        recent_telemetry = [
            {"parameter": m.parameter, "value": m.value_raw, "unit": m.unit}
            for m in session.scalars(
                select(ProcessMeasurement)
                .where(
                    ProcessMeasurement.tenant_id == tenant_id,
                    ProcessMeasurement.asset_id == asset.id,
                )
                .order_by(ProcessMeasurement.observed_at.desc())
                .limit(8)
            ).all()
        ]
        gemini_res = analyze_multimodal_evidence(
            settings,
            asset_external_id=asset_external_id,
            manufacturing_stage=asset.manufacturing_stage,
            source_id=source_id,
            stage1_score=prediction.score,
            telemetry_summary=recent_telemetry,
            image_paths=[absolute_path],
            filename_hint=image.filename or "",
        )
        g_report = gemini_res["report"]
        gemini_row = GeminiAnalysis(
            tenant_id=tenant_id,
            inspection_id=inspection_id,
            gemini_model=str(gemini_res["gemini_model"]),
            prompt_version=str(gemini_res["prompt_version"]),
            schema_version=str(gemini_res["schema_version"]),
            defect_category=g_report.defect_category,
            severity=g_report.severity,
            confidence_score=g_report.confidence_score,
            visual_citations_json=json.dumps(
                {
                    "bounding_boxes": [b.model_dump() for b in g_report.bounding_boxes],
                    "video_timestamps": [t.model_dump() for t in g_report.video_timestamps],
                }
            ),
            advisory_hypotheses_json=json.dumps(
                [h.model_dump() for h in g_report.root_cause_hypotheses]
            ),
            containment_actions_json=json.dumps(g_report.recommended_containment_action),
            visual_evidence_summary=g_report.visual_evidence_summary,
            raw_response_sha256=str(gemini_res["raw_response_sha256"]),
            status=str(gemini_res["status"]),
            latency_ms=float(gemini_res["latency_ms"]),
        )
        session.add(gemini_row)
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="inspection.created",
                target_id=inspection_id,
            )
        )
        session.flush()
        if g_report.severity in {"WARNING", "CRITICAL_STOP"}:
            _, ws_payload = trigger_emergency_alert_sync(
                session,
                settings,
                tenant_id=tenant_id,
                machine=asset,
                inspection_id=inspection_id,
                gemini_analysis_id=gemini_row.id,
                severity=g_report.severity,
                defect_category=g_report.defect_category,
                summary=g_report.visual_evidence_summary,
                actor=principal.actor,
                snapshot_path=absolute_path,
            )
            if ws_payload is not None:
                background_tasks.add_task(
                    ZONE_WS_MANAGER.broadcast_zone,
                    tenant_id,
                    str(ws_payload["zone_id"]),
                    ws_payload,
                )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        absolute_path.unlink(missing_ok=True)
        existing = session.scalar(
            select(Inspection)
            .options(joinedload(Inspection.asset), joinedload(Inspection.prediction))
            .where(
                Inspection.tenant_id == tenant_id,
                Inspection.asset_id == asset.id,
                Inspection.source_id == source_id,
            )
        )
        if existing is not None and (
            existing.image_sha256 == digest
            and existing.product_code == product_code
            and existing.batch_id == batch_id
        ):
            response.status_code = status.HTTP_200_OK
            return _inspection_response(existing)
        raise HTTPException(
            status_code=409, detail="Source observation ID conflicts with an existing record"
        ) from exc
    except SQLAlchemyError as exc:
        session.rollback()
        absolute_path.unlink(missing_ok=True)
        logger.exception("Inspection persistence failed; caller may safely retry the source ID")
        raise HTTPException(
            status_code=503,
            detail="Inspection could not be persisted. Retry using the same source observation ID.",
        ) from exc
    except Exception:
        session.rollback()
        absolute_path.unlink(missing_ok=True)
        raise
    stored = session.scalar(
        select(Inspection)
        .options(joinedload(Inspection.asset), joinedload(Inspection.prediction))
        .where(Inspection.id == inspection_id)
    )
    assert stored is not None
    return _inspection_response(stored)


@router.get("/inspections", response_model=list[InspectionRead])
def list_inspections(
    response: Response,
    session: SessionDep,
    principal: InspectionsReadDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, min_length=1, max_length=200),
    status_filter: Literal[
        "not_evaluated", "normal_pattern_review", "anomaly_review", "inference_error"
    ] | None = Query(default=None, alias="status"),
    asset_external_id: str | None = Query(default=None, min_length=1, max_length=100),
    sort_by: Literal["created_at", "status", "source_id"] = "created_at",
    sort_order: Literal["asc", "desc"] = "desc",
) -> list[InspectionRead]:
    tenant_id = principal.tenant_id
    filters = [Inspection.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(Inspection.owner_user_id == principal.user_id)
    if status_filter is not None:
        filters.append(Inspection.status == status_filter)
    if asset_external_id is not None:
        filters.append(
            Inspection.asset_id.in_(
                select(Asset.id).where(
                    Asset.tenant_id == tenant_id, Asset.external_id == asset_external_id
                )
            )
        )
    if search is not None:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        filters.append(
            or_(
                Inspection.source_id.ilike(pattern, escape="\\"),
                Inspection.product_code.ilike(pattern, escape="\\"),
                Inspection.batch_id.ilike(pattern, escape="\\"),
                Inspection.status.ilike(pattern, escape="\\"),
                Inspection.asset_id.in_(
                    select(Asset.id).where(
                        Asset.tenant_id == tenant_id,
                        Asset.external_id.ilike(pattern, escape="\\"),
                    )
                ),
            )
        )
    total = session.scalar(select(func.count()).select_from(Inspection).where(*filters)) or 0
    response.headers["X-Total-Count"] = str(total)
    response.headers["Cache-Control"] = "private, no-store"
    sort_columns = {
        "created_at": Inspection.created_at,
        "status": Inspection.status,
        "source_id": Inspection.source_id,
    }
    order = asc if sort_order == "asc" else desc
    rows = session.scalars(
        _inspection_query(session, tenant_id, principal=principal)
        .where(*filters)
        .order_by(order(sort_columns[sort_by]), Inspection.id.asc())
        .offset(offset)
        .limit(limit)
    ).unique()
    return [_inspection_response(row) for row in rows]


@router.get("/inspections/summary", response_model=InspectionSummaryRead)
def inspection_summary(
    session: SessionDep, principal: InspectionsReadDep
) -> InspectionSummaryRead:
    filters = [Inspection.tenant_id == principal.tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(Inspection.owner_user_id == principal.user_id)
    rows = session.execute(
        select(Inspection.status, func.count())
        .where(*filters)
        .group_by(Inspection.status)
    ).all()
    by_status = {inspection_status: count for inspection_status, count in rows}
    total = sum(by_status.values())
    return InspectionSummaryRead(
        total=total,
        needs_review=total - by_status.get("normal_pattern_review", 0),
        by_status=by_status,
    )


@router.get("/inspections/{inspection_id}", response_model=InspectionRead)
def get_inspection(
    inspection_id: str, session: SessionDep, principal: InspectionsReadDep
) -> InspectionRead:
    row = session.scalar(
        _inspection_query(session, principal.tenant_id, inspection_id, principal=principal)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    return _inspection_response(row)


@router.get("/inspections/{inspection_id}/image")
def get_inspection_image(
    inspection_id: str, request: Request, session: SessionDep, principal: InspectionsReadDep
) -> FileResponse:
    tenant_id = principal.tenant_id
    filters = [Inspection.id == inspection_id, Inspection.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(Inspection.owner_user_id == principal.user_id)
    row = session.scalar(select(Inspection).where(*filters))
    if row is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    storage_root = request.app.state.settings.storage_path.resolve()
    path = (storage_root / Path(row.image_key)).resolve()
    if storage_root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Image is unavailable")
    return FileResponse(path, headers={"Cache-Control": "private, no-store"})


@router.get("/inspections/{inspection_id}/reviews", response_model=list[ReviewRead])
def list_reviews(
    inspection_id: str,
    session: SessionDep,
    principal: InspectionsReadDep,
) -> list[ReviewRead]:
    tenant_id = principal.tenant_id
    filters = [Inspection.id == inspection_id, Inspection.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(Inspection.owner_user_id == principal.user_id)
    inspection = session.scalar(select(Inspection).where(*filters))
    if inspection is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    rows = session.scalars(
        select(Review)
        .where(Review.inspection_id == inspection.id)
        .order_by(Review.created_at.desc())
    ).all()
    return [
        ReviewRead(
            id=row.id,
            inspection_id=row.inspection_id,
            disposition=row.disposition,
            reason=row.reason,
            reviewer=row.reviewer,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post(
    "/inspections/{inspection_id}/reviews",
    response_model=ReviewRead,
    status_code=status.HTTP_201_CREATED,
)
def add_review(
    inspection_id: str,
    payload: ReviewCreate,
    session: SessionDep,
    principal: ReviewsWriteDep,
) -> Review:
    tenant_id = principal.tenant_id
    filters = [Inspection.id == inspection_id, Inspection.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        filters.append(Inspection.owner_user_id == principal.user_id)
    inspection = session.scalar(select(Inspection).where(*filters))
    if inspection is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    review = Review(
        inspection_id=inspection_id,
        reviewer=principal.actor,
        disposition=payload.disposition,
        reason=payload.reason,
    )
    session.add(review)
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action=f"inspection.review.{payload.disposition}",
            target_id=inspection_id,
        )
    )
    session.commit()
    session.refresh(review)
    return review


@router.post(
    "/inspections/videos",
    response_model=InspectionRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_video_inspection(
    request: Request,
    background_tasks: BackgroundTasks,
    session: SessionDep,
    principal: InspectionsWriteDep,
    asset_external_id: Annotated[str, Form(min_length=1, max_length=100)],
    source_id: Annotated[str, Form(min_length=1, max_length=200)],
    product_code: Annotated[str, Form(min_length=1, max_length=100)],
    batch_id: Annotated[str, Form(min_length=1, max_length=100)],
    video: Annotated[UploadFile, File()],
) -> InspectionRead:
    settings: Settings = request.app.state.settings
    tenant_id = principal.tenant_id
    asset = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id, Asset.external_id == asset_external_id
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Registered asset not found")

    raw = await video.read(settings.max_video_bytes + 1)
    if not raw or len(raw) > settings.max_video_bytes:
        raise HTTPException(
            status_code=413, detail="Video is empty or exceeds the configured size limit"
        )
    try:
        ext = validate_video_container(raw, video.filename or "", video.content_type)
    except ValueError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc

    inspection_id = str(uuid4())
    video_sha = hashlib.sha256(raw).hexdigest()
    storage_root = settings.storage_path.resolve()
    rel_video = Path("tenants") / tenant_id / "inspections" / f"{inspection_id}{ext}"
    abs_video = (storage_root / rel_video).resolve()
    abs_video.parent.mkdir(parents=True, exist_ok=True)
    abs_video.write_bytes(raw)

    keyframe_dir = (storage_root / "tenants" / tenant_id / "inspections" / inspection_id).resolve()
    meta, keyframes = probe_and_extract_keyframes(abs_video, output_dir=keyframe_dir)
    primary_kf_path = keyframes[0][0]
    primary_kf_rel = primary_kf_path.relative_to(storage_root).as_posix()

    inspection = Inspection(
        id=inspection_id,
        tenant_id=tenant_id,
        asset_id=asset.id,
        source_track="manual_upload",
        source_id=source_id,
        product_code=product_code,
        batch_id=batch_id,
        image_key=primary_kf_rel,
        image_sha256=video_sha,
        image_width=meta.width_px,
        image_height=meta.height_px,
        owner_user_id=principal.user_id,
        status="not_evaluated",
    )
    session.add(inspection)
    session.flush()

    session.add(
        MediaArtifact(
            tenant_id=tenant_id,
            inspection_id=inspection_id,
            artifact_type="raw_video",
            storage_rel_path=rel_video.as_posix(),
            mime_type=video.content_type or "video/mp4",
            byte_size=len(raw),
            sha256=video_sha,
            width_px=meta.width_px,
            height_px=meta.height_px,
            duration_ms=meta.duration_ms,
            fps=meta.fps,
        )
    )
    for kf_path, ts_ms in keyframes:
        kf_bytes = kf_path.read_bytes()
        session.add(
            MediaArtifact(
                tenant_id=tenant_id,
                inspection_id=inspection_id,
                artifact_type="keyframe",
                storage_rel_path=kf_path.relative_to(storage_root).as_posix(),
                mime_type="image/png",
                byte_size=len(kf_bytes),
                sha256=hashlib.sha256(kf_bytes).hexdigest(),
                width_px=320,
                height_px=180,
                frame_timestamp_ms=ts_ms,
            )
        )

    gemini_res = analyze_multimodal_evidence(
        settings,
        asset_external_id=asset_external_id,
        manufacturing_stage=asset.manufacturing_stage,
        source_id=source_id,
        stage1_score=None,
        telemetry_summary=[],
        image_paths=[p for p, _ in keyframes],
        filename_hint=video.filename or "",
    )
    g_report = gemini_res["report"]
    if g_report.severity in {"WARNING", "CRITICAL_STOP"}:
        inspection.status = "anomaly_review"
    else:
        inspection.status = "normal_pattern_review"

    gemini_row = GeminiAnalysis(
        tenant_id=tenant_id,
        inspection_id=inspection_id,
        gemini_model=str(gemini_res["gemini_model"]),
        prompt_version=str(gemini_res["prompt_version"]),
        schema_version=str(gemini_res["schema_version"]),
        defect_category=g_report.defect_category,
        severity=g_report.severity,
        confidence_score=g_report.confidence_score,
        visual_citations_json=json.dumps(
            {
                "bounding_boxes": [b.model_dump() for b in g_report.bounding_boxes],
                "video_timestamps": [t.model_dump() for t in g_report.video_timestamps],
            }
        ),
        advisory_hypotheses_json=json.dumps(
            [h.model_dump() for h in g_report.root_cause_hypotheses]
        ),
        containment_actions_json=json.dumps(g_report.recommended_containment_action),
        visual_evidence_summary=g_report.visual_evidence_summary,
        raw_response_sha256=str(gemini_res["raw_response_sha256"]),
        status=str(gemini_res["status"]),
        latency_ms=float(gemini_res["latency_ms"]),
    )
    session.add(gemini_row)
    session.flush()
    if g_report.severity in {"WARNING", "CRITICAL_STOP"}:
        _, ws_payload = trigger_emergency_alert_sync(
            session,
            settings,
            tenant_id=tenant_id,
            machine=asset,
            inspection_id=inspection_id,
            gemini_analysis_id=gemini_row.id,
            severity=g_report.severity,
            defect_category=g_report.defect_category,
            summary=g_report.visual_evidence_summary,
            actor=principal.actor,
            snapshot_path=primary_kf_path,
        )
        if ws_payload is not None:
            background_tasks.add_task(
                ZONE_WS_MANAGER.broadcast_zone,
                tenant_id,
                str(ws_payload["zone_id"]),
                ws_payload,
            )
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action="inspection.video.created",
            target_id=inspection_id,
        )
    )
    session.commit()
    stored = session.scalar(
        select(Inspection)
        .options(joinedload(Inspection.asset), joinedload(Inspection.prediction))
        .where(Inspection.id == inspection_id)
    )
    assert stored is not None
    return _inspection_response(stored)


@router.get("/inspections/{inspection_id}/artifacts", response_model=list[MediaArtifactRead])
def list_inspection_artifacts(
    inspection_id: str, session: SessionDep, principal: InspectionsReadDep
) -> list[MediaArtifact]:
    insp = session.scalar(
        select(Inspection).where(
            Inspection.id == inspection_id, Inspection.tenant_id == principal.tenant_id
        )
    )
    if insp is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    return list(
        session.scalars(
            select(MediaArtifact)
            .where(MediaArtifact.inspection_id == inspection_id)
            .order_by(MediaArtifact.created_at.asc())
        ).all()
    )


@router.get("/inspections/{inspection_id}/artifacts/{artifact_id}")
def get_inspection_artifact_file(
    inspection_id: str,
    artifact_id: str,
    request: Request,
    session: SessionDep,
    principal: InspectionsReadDep,
) -> FileResponse:
    art = session.scalar(
        select(MediaArtifact).where(
            MediaArtifact.id == artifact_id,
            MediaArtifact.inspection_id == inspection_id,
            MediaArtifact.tenant_id == principal.tenant_id,
        )
    )
    if art is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    storage_root = request.app.state.settings.storage_path.resolve()
    path = (storage_root / Path(art.storage_rel_path)).resolve()
    if storage_root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Artifact bytes unavailable")
    return FileResponse(
        path, media_type=art.mime_type, headers={"Cache-Control": "private, no-store"}
    )


@router.get("/inspections/{inspection_id}/gemini-analysis", response_model=GeminiAnalysisRead)
def get_gemini_analysis(
    inspection_id: str, session: SessionDep, principal: InspectionsReadDep
) -> GeminiAnalysisRead:
    row = session.scalar(
        select(GeminiAnalysis)
        .where(
            GeminiAnalysis.inspection_id == inspection_id,
            GeminiAnalysis.tenant_id == principal.tenant_id,
        )
        .order_by(GeminiAnalysis.created_at.desc())
        .limit(1)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Gemini analysis not found for inspection")
    return GeminiAnalysisRead(
        id=row.id,
        inspection_id=row.inspection_id,
        gemini_model=row.gemini_model,
        prompt_version=row.prompt_version,
        schema_version=row.schema_version,
        defect_category=row.defect_category,
        severity=row.severity,
        confidence_score=row.confidence_score,
        visual_citations=json.loads(row.visual_citations_json),
        advisory_hypotheses=json.loads(row.advisory_hypotheses_json),
        containment_actions=json.loads(row.containment_actions_json),
        visual_evidence_summary=row.visual_evidence_summary,
        raw_response_sha256=row.raw_response_sha256,
        status=row.status,
        latency_ms=row.latency_ms,
        created_at=row.created_at,
    )
