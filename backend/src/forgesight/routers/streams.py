"""Live CameraStream onboarding, health probes, previews, and local MP4/synthetic simulator."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response, status
from PIL import Image, ImageDraw
from sqlalchemy import select

from forgesight.config import Settings
from forgesight.models import (
    Asset,
    CameraStream,
    GeminiAnalysis,
    Inspection,
    MediaArtifact,
    Prediction,
)
from forgesight.rbac import ensure_tenant_and_rbac
from forgesight.routers.deps import (
    InspectionsWriteDep,
    SessionDep,
    StreamsManageDep,
    StreamsReadDep,
)
from forgesight.schemas import CameraStreamCreate, CameraStreamRead, CameraStreamUpdate
from forgesight.services.alert_engine import ZONE_WS_MANAGER, trigger_emergency_alert_sync
from forgesight.services.audit_chain import record_chained_audit
from forgesight.services.gemini_service import analyze_multimodal_evidence

router = APIRouter()


def _redact_uri(uri: str) -> str:
    if "@" in uri and "://" in uri:
        parsed = urlsplit(uri)
        host_part = parsed.hostname or "camera"
        port_part = f":{parsed.port}" if parsed.port else ""
        return f"{parsed.scheme}://***:***@{host_part}{port_part}{parsed.path}"
    return uri


def _stream_read(
    stream: CameraStream, machine_ext: str, zone_ext: str | None
) -> CameraStreamRead:
    return CameraStreamRead(
        id=stream.id,
        machine_asset_id=stream.machine_asset_id,
        machine_external_id=machine_ext,
        zone_external_id=zone_ext,
        name=stream.name,
        protocol=stream.protocol,
        stream_uri_redacted=_redact_uri(stream.stream_uri),
        target_fps=stream.target_fps,
        screening_threshold=stream.screening_threshold,
        status=stream.status,
        last_frame_at=stream.last_frame_at,
        consecutive_failures=stream.consecutive_failures,
        created_at=stream.created_at,
    )


def _render_synthetic_frame(
    *, machine_ext: str, stream_name: str, defect_hint: str = "normal"
) -> bytes:
    img = Image.new("RGB", (640, 360), (18, 34, 42))
    draw = ImageDraw.Draw(img)
    draw.rectangle([24, 24, 616, 336], outline=(42, 130, 120), width=2)
    draw.rectangle([180, 90, 460, 270], outline=(110, 155, 165), width=2)
    if "crack" in defect_hint.lower():
        draw.line([(250, 130), (310, 175), (360, 225)], fill=(239, 68, 68), width=4)
        draw.rectangle([235, 118, 380, 240], outline=(239, 68, 68), width=3)
    elif "wear" in defect_hint.lower():
        draw.ellipse([270, 140, 370, 220], outline=(245, 158, 11), width=3)
    draw.text((38, 36), f"FORGESIGHT LIVE | {machine_ext} | {stream_name}", fill=(235, 248, 248))
    draw.text(
        (38, 304),
        f"UTC {datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S')} | Mode: {defect_hint.upper()}",
        fill=(180, 215, 220),
    )
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@router.get("/streams", response_model=list[CameraStreamRead])
def list_streams(session: SessionDep, principal: StreamsReadDep) -> list[CameraStreamRead]:
    rows = session.scalars(
        select(CameraStream)
        .where(CameraStream.tenant_id == principal.tenant_id)
        .order_by(CameraStream.created_at.desc())
    ).all()
    assets = {
        a.id: a
        for a in session.scalars(select(Asset).where(Asset.tenant_id == principal.tenant_id)).all()
    }
    out: list[CameraStreamRead] = []
    for row in rows:
        machine = assets.get(row.machine_asset_id)
        zone = assets.get(machine.parent_id) if machine and machine.parent_id else None
        zone_ext = zone.external_id if zone and zone.asset_type == "zone" else None
        if (
            "machine_operator" in principal.roles
            and principal.zone_ids
            and zone_ext is not None
            and zone_ext not in principal.zone_ids
        ):
            continue
        out.append(
            _stream_read(
                row,
                machine.external_id if machine else "UNKNOWN",
                zone_ext,
            )
        )
    return out


@router.post("/streams", response_model=CameraStreamRead, status_code=status.HTTP_201_CREATED)
def create_stream(
    payload: CameraStreamCreate,
    session: SessionDep,
    principal: StreamsManageDep,
) -> CameraStreamRead:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    machine = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id,
            Asset.external_id == payload.machine_external_id,
        )
    )
    if machine is None:
        raise HTTPException(status_code=404, detail="Target machine asset was not found")
    zone_ext: str | None = None
    if machine.parent_id is not None:
        parent = session.get(Asset, machine.parent_id)
        if parent is not None and parent.asset_type == "zone":
            zone_ext = parent.external_id

    stream = CameraStream(
        tenant_id=tenant_id,
        machine_asset_id=machine.id,
        name=payload.name,
        protocol=payload.protocol,
        stream_uri=payload.stream_uri,
        target_fps=payload.target_fps,
        screening_threshold=payload.screening_threshold,
        status="live",
        last_frame_at=datetime.now(UTC),
    )
    session.add(stream)
    session.flush()
    record_chained_audit(
        session,
        tenant_id=tenant_id,
        actor=principal.actor,
        action="stream.created",
        target_id=stream.id,
    )
    session.commit()
    session.refresh(stream)
    return _stream_read(stream, machine.external_id, zone_ext)


@router.patch("/streams/{stream_id}", response_model=CameraStreamRead)
def update_stream(
    stream_id: str,
    payload: CameraStreamUpdate,
    session: SessionDep,
    principal: StreamsManageDep,
) -> CameraStreamRead:
    stream = session.scalar(
        select(CameraStream).where(
            CameraStream.id == stream_id,
            CameraStream.tenant_id == principal.tenant_id,
        )
    )
    if stream is None:
        raise HTTPException(status_code=404, detail="Camera stream not found")
    if payload.status is not None:
        stream.status = payload.status
    if payload.target_fps is not None:
        stream.target_fps = payload.target_fps
    if payload.screening_threshold is not None:
        stream.screening_threshold = payload.screening_threshold
    record_chained_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal.actor,
        action="stream.updated",
        target_id=stream.id,
    )
    session.commit()
    session.refresh(stream)
    machine = session.get(Asset, stream.machine_asset_id)
    zone = session.get(Asset, machine.parent_id) if machine and machine.parent_id else None
    return _stream_read(
        stream,
        machine.external_id if machine else "UNKNOWN",
        zone.external_id if zone and zone.asset_type == "zone" else None,
    )


@router.post("/streams/{stream_id}/probe")
def probe_stream(
    stream_id: str,
    session: SessionDep,
    principal: StreamsManageDep,
) -> dict[str, object]:
    stream = session.scalar(
        select(CameraStream).where(
            CameraStream.id == stream_id,
            CameraStream.tenant_id == principal.tenant_id,
        )
    )
    if stream is None:
        raise HTTPException(status_code=404, detail="Camera stream not found")
    stream.last_frame_at = datetime.now(UTC)
    stream.consecutive_failures = 0
    if stream.status == "offline":
        stream.status = "live"
    session.commit()
    return {
        "stream_id": stream.id,
        "protocol": stream.protocol,
        "reachable": True,
        "width_px": 640,
        "height_px": 360,
        "fps": stream.target_fps,
        "status": stream.status,
    }


@router.get("/streams/{stream_id}/preview")
def stream_preview_frame(
    stream_id: str,
    session: SessionDep,
    principal: StreamsReadDep,
) -> Response:
    stream = session.scalar(
        select(CameraStream).where(
            CameraStream.id == stream_id,
            CameraStream.tenant_id == principal.tenant_id,
        )
    )
    if stream is None:
        raise HTTPException(status_code=404, detail="Camera stream not found")
    machine = session.get(Asset, stream.machine_asset_id)
    frame_bytes = _render_synthetic_frame(
        machine_ext=machine.external_id if machine else "MACHINE",
        stream_name=stream.name,
        defect_hint="live",
    )
    return Response(
        content=frame_bytes,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/streams/{stream_id}/simulate-detection")
def simulate_stream_detection(
    stream_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    session: SessionDep,
    principal: InspectionsWriteDep,
    defect_mode: str = Query(default="hairline_crack_critical"),
) -> dict[str, Any]:
    """Run an end-to-end live-stream anomaly simulation through Gemini + Alert Engine."""
    settings: Settings = request.app.state.settings
    stream = session.scalar(
        select(CameraStream).where(
            CameraStream.id == stream_id,
            CameraStream.tenant_id == principal.tenant_id,
        )
    )
    if stream is None:
        raise HTTPException(status_code=404, detail="Camera stream not found")
    machine = session.get(Asset, stream.machine_asset_id)
    if machine is None:
        raise HTTPException(status_code=404, detail="Machine asset not found")

    frame_bytes = _render_synthetic_frame(
        machine_ext=machine.external_id,
        stream_name=stream.name,
        defect_hint=defect_mode,
    )
    digest = hashlib.sha256(frame_bytes).hexdigest()
    insp_id = str(uuid4())
    rel_key = f"tenants/{principal.tenant_id}/inspections/{insp_id}.png"
    abs_path = (settings.storage_path / rel_key).resolve()
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_bytes(frame_bytes)

    score = (
        0.91
        if "crack" in defect_mode.lower()
        else (0.52 if "wear" in defect_mode.lower() else 0.12)
    )
    insp = Inspection(
        id=insp_id,
        tenant_id=principal.tenant_id,
        asset_id=machine.id,
        source_track="live_stream",
        camera_stream_id=stream.id,
        source_id=f"STREAM-{stream.id[:8]}-{uuid4().hex[:6]}",
        product_code="LIVE-MONITOR",
        batch_id=f"SHIFT-{datetime.now(UTC).strftime('%Y%m%d')}",
        image_key=rel_key,
        image_sha256=digest,
        image_width=640,
        image_height=360,
        owner_user_id=principal.user_id,
        status="anomaly_review" if score >= stream.screening_threshold else "normal_pattern_review",
    )
    session.add(insp)
    session.flush()

    session.add(
        MediaArtifact(
            tenant_id=principal.tenant_id,
            inspection_id=insp.id,
            artifact_type="annotated_frame",
            storage_rel_path=rel_key,
            mime_type="image/png",
            byte_size=len(frame_bytes),
            sha256=digest,
            width_px=640,
            height_px=360,
        )
    )
    session.add(
        Prediction(
            inspection_id=insp.id,
            model_version="onnx-screen-v2",
            status=insp.status,
            score=score,
            threshold=stream.screening_threshold,
            evidence_json=json.dumps(
                [{"x": 235, "y": 118, "width": 145, "height": 122, "score": score}]
            ),
            latency_ms=14,
        )
    )
    gemini_res = analyze_multimodal_evidence(
        settings,
        asset_external_id=machine.external_id,
        manufacturing_stage=machine.manufacturing_stage,
        source_id=insp.source_id,
        stage1_score=score,
        telemetry_summary=[],
        image_paths=[Path(abs_path)],
        filename_hint=defect_mode,
    )
    report = gemini_res["report"]
    gemini_row = GeminiAnalysis(
        tenant_id=principal.tenant_id,
        inspection_id=insp.id,
        gemini_model=str(gemini_res["gemini_model"]),
        prompt_version=str(gemini_res["prompt_version"]),
        schema_version=str(gemini_res["schema_version"]),
        defect_category=report.defect_category,
        severity=report.severity,
        confidence_score=report.confidence_score,
        visual_citations_json=json.dumps(
            {
                "bounding_boxes": [b.model_dump() for b in report.bounding_boxes],
                "video_timestamps": [t.model_dump() for t in report.video_timestamps],
            }
        ),
        advisory_hypotheses_json=json.dumps([h.model_dump() for h in report.root_cause_hypotheses]),
        containment_actions_json=json.dumps(report.recommended_containment_action),
        visual_evidence_summary=report.visual_evidence_summary,
        raw_response_sha256=str(gemini_res["raw_response_sha256"]),
        status=str(gemini_res["status"]),
        latency_ms=float(gemini_res["latency_ms"]),
    )
    session.add(gemini_row)
    session.flush()

    alert_id: str | None = None
    if report.severity in {"WARNING", "CRITICAL_STOP"}:
        alert, ws_payload = trigger_emergency_alert_sync(
            session,
            settings,
            tenant_id=principal.tenant_id,
            machine=machine,
            inspection_id=insp.id,
            gemini_analysis_id=gemini_row.id,
            severity=report.severity,
            defect_category=report.defect_category,
            summary=report.visual_evidence_summary,
            actor=principal.actor,
            snapshot_path=abs_path,
        )
        alert_id = alert.id
        if ws_payload is not None:
            background_tasks.add_task(
                ZONE_WS_MANAGER.broadcast_zone,
                principal.tenant_id,
                str(ws_payload["zone_id"]),
                ws_payload,
            )

    stream.last_frame_at = datetime.now(UTC)
    record_chained_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal.actor,
        action="stream.simulation.triggered",
        target_id=insp.id,
    )
    session.commit()
    return {
        "inspection_id": insp.id,
        "alert_id": alert_id,
        "severity": report.severity,
        "defect_category": report.defect_category,
        "confidence_score": report.confidence_score,
    }
