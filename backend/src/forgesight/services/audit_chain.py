"""Append-only SHA-256 hash-chained AuditEvent persistence and verification."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from forgesight.models import AuditEvent

GENESIS_HASH = "0" * 64


def _compute_event_hash(
    *,
    prev_hash: str,
    tenant_id: str,
    actor: str,
    action: str,
    target_id: str,
    created_at_iso: str,
) -> str:
    payload = f"{prev_hash}|{tenant_id}|{actor}|{action}|{target_id}|{created_at_iso}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def record_chained_audit(
    session: Session,
    *,
    tenant_id: str,
    actor: str,
    action: str,
    target_id: str,
) -> AuditEvent:
    latest = session.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.tenant_id == tenant_id,
            AuditEvent.event_hash.is_not(None),
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(1)
    )
    prev_hash = (latest.event_hash or GENESIS_HASH) if latest is not None else GENESIS_HASH
    ts = datetime.now(UTC)
    if latest is not None:
        latest_ts = (
            latest.created_at.replace(tzinfo=UTC)
            if latest.created_at.tzinfo is None
            else latest.created_at
        )
        if ts <= latest_ts:
            ts = latest_ts + timedelta(microseconds=1)
    event_hash = _compute_event_hash(
        prev_hash=prev_hash,
        tenant_id=tenant_id,
        actor=actor,
        action=action,
        target_id=target_id,
        created_at_iso=ts.isoformat(),
    )
    row = AuditEvent(
        tenant_id=tenant_id,
        actor=actor,
        action=action,
        target_id=target_id,
        prev_hash=prev_hash,
        event_hash=event_hash,
        created_at=ts,
    )
    session.add(row)
    session.flush()
    return row


def verify_audit_chain(session: Session, *, tenant_id: str) -> dict[str, object]:
    rows = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.tenant_id == tenant_id)
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
    ).all()
    chained = [row for row in rows if row.event_hash is not None]
    broken_ids: list[str] = []
    expected_prev = GENESIS_HASH
    for idx, row in enumerate(chained):
        ts = row.created_at.replace(tzinfo=UTC) if row.created_at.tzinfo is None else row.created_at
        if idx > 0 and row.prev_hash != expected_prev:
            broken_ids.append(row.id)
        expected = _compute_event_hash(
            prev_hash=row.prev_hash or GENESIS_HASH,
            tenant_id=row.tenant_id,
            actor=row.actor,
            action=row.action,
            target_id=row.target_id,
            created_at_iso=ts.astimezone(UTC).isoformat(),
        )
        if row.event_hash != expected:
            broken_ids.append(row.id)
        expected_prev = row.event_hash or GENESIS_HASH
    return {
        "tenant_id": tenant_id,
        "total_events": len(rows),
        "chained_events": len(chained),
        "chain_valid": len(broken_ids) == 0,
        "broken_event_ids": sorted(set(broken_ids)),
    }
