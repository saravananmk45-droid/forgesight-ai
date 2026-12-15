"""Emergency Alerting, WebSocket Zone HMI push, Acknowledgement & QE Resolution routes."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from forgesight.config import Settings
from forgesight.models import AlertEvent, Asset, NotificationDelivery, Review
from forgesight.oidc import JWKSCache
from forgesight.routers.deps import (
    AlertsAckDep,
    AlertsReadDep,
    AlertsResolveDep,
    AuditReadDep,
    SessionDep,
)
from forgesight.schemas import (
    AlertAcknowledgeRequest,
    AlertEventRead,
    AlertResolveRequest,
    NotificationDeliveryRead,
)
from forgesight.services.alert_engine import ZONE_WS_MANAGER
from forgesight.services.audit_chain import record_chained_audit

router = APIRouter()


def _alert_read(
    session: Session, alert: AlertEvent, assets_by_id: dict[str, Asset]
) -> AlertEventRead:
    deliveries = session.scalars(
        select(NotificationDelivery)
        .where(NotificationDelivery.alert_event_id == alert.id)
        .order_by(NotificationDelivery.dispatched_at.asc())
    ).all()
    machine = assets_by_id.get(alert.machine_asset_id)
    zone = assets_by_id.get(alert.zone_asset_id) if alert.zone_asset_id else None
    return AlertEventRead(
        id=alert.id,
        zone_external_id=zone.external_id if zone else None,
        machine_external_id=machine.external_id if machine else "UNKNOWN",
        inspection_id=alert.inspection_id,
        gemini_analysis_id=alert.gemini_analysis_id,
        severity=alert.severity,
        defect_category=alert.defect_category,
        deduplicated_parent_id=alert.deduplicated_parent_id,
        status=alert.status,
        detected_at=alert.detected_at,
        acknowledged_by=alert.acknowledged_by,
        acknowledged_at=alert.acknowledged_at,
        machine_stopped_at=alert.machine_stopped_at,
        ack_note=alert.ack_note,
        resolved_by=alert.resolved_by,
        resolved_at=alert.resolved_at,
        resolution_note=alert.resolution_note,
        deliveries=[NotificationDeliveryRead.model_validate(d) for d in deliveries],
    )


@router.get("/alerts", response_model=list[AlertEventRead])
def list_alerts(
    session: SessionDep,
    principal: AlertsReadDep,
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
) -> list[AlertEventRead]:
    stmt = select(AlertEvent).where(AlertEvent.tenant_id == principal.tenant_id)
    if status_filter:
        stmt = stmt.where(AlertEvent.status == status_filter)
    if severity:
        stmt = stmt.where(AlertEvent.severity == severity)
    rows = session.scalars(stmt.order_by(AlertEvent.detected_at.desc()).limit(100)).all()
    assets_by_id = {
        a.id: a
        for a in session.scalars(select(Asset).where(Asset.tenant_id == principal.tenant_id)).all()
    }
    return [_alert_read(session, row, assets_by_id) for row in rows]


@router.post("/alerts/{alert_id}/acknowledge", response_model=AlertEventRead)
def acknowledge_alert(
    alert_id: str,
    payload: AlertAcknowledgeRequest,
    session: SessionDep,
    principal: AlertsAckDep,
) -> AlertEventRead:
    alert = session.scalar(
        select(AlertEvent).where(
            AlertEvent.id == alert_id,
            AlertEvent.tenant_id == principal.tenant_id,
        )
    )
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert event not found")
    if alert.status == "resolved":
        raise HTTPException(status_code=409, detail="Alert is already resolved")
    now = datetime.now(UTC)
    alert.status = "acknowledged"
    alert.acknowledged_by = principal.actor
    alert.acknowledged_at = now
    if payload.machine_stopped_confirmed:
        alert.machine_stopped_at = now
    alert.ack_note = payload.note.strip() or None
    record_chained_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal.actor,
        action="alert.acknowledged",
        target_id=alert.id,
    )
    session.commit()
    session.refresh(alert)
    assets_by_id = {
        a.id: a
        for a in session.scalars(select(Asset).where(Asset.tenant_id == principal.tenant_id)).all()
    }
    return _alert_read(session, alert, assets_by_id)


@router.post("/alerts/{alert_id}/resolve", response_model=AlertEventRead)
def resolve_alert(
    alert_id: str,
    payload: AlertResolveRequest,
    session: SessionDep,
    principal: AlertsResolveDep,
) -> AlertEventRead:
    alert = session.scalar(
        select(AlertEvent).where(
            AlertEvent.id == alert_id,
            AlertEvent.tenant_id == principal.tenant_id,
        )
    )
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert event not found")
    if alert.status == "resolved":
        raise HTTPException(status_code=409, detail="Alert is already resolved")
    now = datetime.now(UTC)
    alert.status = "resolved"
    alert.resolved_by = principal.actor
    alert.resolved_at = now
    alert.resolution_note = payload.note.strip()
    session.add(
        Review(
            inspection_id=alert.inspection_id,
            disposition=payload.disposition,
            reason=payload.note.strip(),
            reviewer=principal.actor,
        )
    )
    record_chained_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal.actor,
        action="alert.resolved",
        target_id=alert.id,
    )
    session.commit()
    session.refresh(alert)
    assets_by_id = {
        a.id: a
        for a in session.scalars(select(Asset).where(Asset.tenant_id == principal.tenant_id)).all()
    }
    return _alert_read(session, alert, assets_by_id)


@router.get("/alerts/sla-report")
def alert_sla_report(session: SessionDep, principal: AuditReadDep) -> dict[str, object]:
    rows = session.scalars(
        select(AlertEvent)
        .where(AlertEvent.tenant_id == principal.tenant_id)
        .order_by(AlertEvent.detected_at.desc())
        .limit(500)
    ).all()
    ack_latencies: list[float] = []
    resolve_latencies: list[float] = []
    for row in rows:
        det = (
            row.detected_at.replace(tzinfo=UTC)
            if row.detected_at.tzinfo is None
            else row.detected_at
        )
        if row.acknowledged_at is not None:
            ack = (
                row.acknowledged_at.replace(tzinfo=UTC)
                if row.acknowledged_at.tzinfo is None
                else row.acknowledged_at
            )
            ack_latencies.append(round((ack - det).total_seconds(), 3))
        if row.resolved_at is not None:
            res = (
                row.resolved_at.replace(tzinfo=UTC)
                if row.resolved_at.tzinfo is None
                else row.resolved_at
            )
            resolve_latencies.append(round((res - det).total_seconds(), 3))
    return {
        "tenant_id": principal.tenant_id,
        "total_alerts": len(rows),
        "open_alerts": sum(1 for r in rows if r.status == "open"),
        "acknowledged_alerts": sum(1 for r in rows if r.status == "acknowledged"),
        "resolved_alerts": sum(1 for r in rows if r.status == "resolved"),
        "avg_ack_seconds": (
            round(sum(ack_latencies) / len(ack_latencies), 3) if ack_latencies else 0.0
        ),
        "avg_resolve_seconds": round(sum(resolve_latencies) / len(resolve_latencies), 3)
        if resolve_latencies
        else 0.0,
    }


@router.websocket("/ws/zones/{zone_id}/alerts")
async def zone_alerts_websocket(websocket: WebSocket, zone_id: str) -> None:
    """Real-time Zone HMI containment & TTS voice announcement push channel."""
    settings: Settings = websocket.app.state.settings
    tenant_id = websocket.query_params.get("tenant_id") or settings.tenant_id
    token = websocket.query_params.get("token")
    if token and settings.auth_mode != "local":
        try:
            from forgesight.oidc import verify_oidc_jwt

            jwks_cache: JWKSCache = websocket.app.state.jwks_cache
            claims = verify_oidc_jwt(token, settings, jwks_cache)
            if claims.tenant_id:
                tenant_id = claims.tenant_id
            if (
                claims.zone_ids
                and zone_id not in claims.zone_ids
                and "machine_operator" in claims.roles
            ):
                await websocket.close(code=4403)
                return
        except Exception:
            await websocket.close(code=4401)
            return

    await ZONE_WS_MANAGER.connect(tenant_id, zone_id, websocket)
    try:
        while True:
            try:
                msg = await asyncio.wait_for(websocket.receive_text(), timeout=15.0)
                if msg == "ping":
                    await websocket.send_json({"type": "pong"})
            except TimeoutError:
                await websocket.send_json({"type": "ping"})
    except WebSocketDisconnect:
        ZONE_WS_MANAGER.disconnect(tenant_id, zone_id, websocket)
    except Exception:
        ZONE_WS_MANAGER.disconnect(tenant_id, zone_id, websocket)
