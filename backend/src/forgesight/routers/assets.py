"""Asset hierarchy, products, components, production batches, and maintenance records."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from forgesight.models import (
    AIModel,
    Asset,
    AuditEvent,
    Component,
    Inspection,
    MaintenanceRecord,
    ProcessFingerprint,
    ProcessMeasurement,
    Product,
    ProductionBatch,
    ZoneTerminal,
)
from forgesight.rbac import ensure_tenant_and_rbac
from forgesight.routers.deps import (
    AssetsReadDep,
    AssetsWriteDep,
    MaintenanceWriteDep,
    ProductsReadDep,
    ProductsWriteDep,
    SessionDep,
    StreamsReadDep,
    TerminalsManageDep,
)
from forgesight.schemas import (
    AssetCreate,
    AssetRead,
    BatchCreate,
    BatchRead,
    BatchStatusUpdate,
    ComponentCreate,
    ComponentRead,
    MaintenanceCreate,
    MaintenanceRead,
    ProductCreate,
    ProductRead,
    ZoneTerminalCreate,
    ZoneTerminalRead,
)
from forgesight.services.alert_engine import ZONE_WS_MANAGER

router = APIRouter()

_BATCH_TRANSITIONS: dict[str, set[str]] = {
    "open": {"completed", "on_hold", "closed"},
    "on_hold": {"open", "completed", "closed"},
    "completed": {"closed"},
    "closed": set(),
}


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _windows_overlap(
    start_a: datetime,
    end_a: datetime | None,
    start_b: datetime,
    end_b: datetime | None,
) -> bool:
    a0 = _as_utc(start_a)
    a1 = _as_utc(end_a) if end_a is not None else None
    b0 = _as_utc(start_b)
    b1 = _as_utc(end_b) if end_b is not None else None
    return (a1 is None or a1 > b0) and (b1 is None or b1 > a0)


@router.post("/assets", response_model=AssetRead, status_code=status.HTTP_201_CREATED)
def create_asset(
    payload: AssetCreate, session: SessionDep, principal: AssetsWriteDep
) -> Asset:
    tenant_id = principal.tenant_id
    parent_id: str | None = None
    if payload.parent_external_id is not None:
        parent = session.scalar(
            select(Asset).where(
                Asset.tenant_id == tenant_id,
                Asset.external_id == payload.parent_external_id,
            )
        )
        if parent is None:
            raise HTTPException(status_code=404, detail="Parent asset not found")
        parent_id = parent.id
    asset = Asset(
        tenant_id=tenant_id,
        parent_id=parent_id,
        external_id=payload.external_id,
        name=payload.name,
        asset_type=payload.asset_type,
        manufacturing_stage=payload.manufacturing_stage,
    )
    session.add(asset)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="asset.created",
                target_id=asset.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="An asset with this scoped identifier already exists"
        ) from exc
    session.refresh(asset)
    return asset


@router.get("/assets", response_model=list[AssetRead])
def list_assets(session: SessionDep, principal: AssetsReadDep) -> list[Asset]:
    tenant_id = principal.tenant_id
    return list(
        session.scalars(select(Asset).where(Asset.tenant_id == tenant_id).order_by(Asset.name))
    )


@router.delete(
    "/assets/{external_id}",
    responses={
        404: {"description": "Registered asset was not found"},
        409: {"description": "Asset has dependent children, inspections, or telemetry"},
    },
)
def delete_asset(
    external_id: str, session: SessionDep, principal: AssetsWriteDep
) -> dict[str, str]:
    tenant_id = principal.tenant_id
    asset = session.scalar(
        select(Asset).where(Asset.tenant_id == tenant_id, Asset.external_id == external_id)
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")

    dependency_checks = (
        select(func.count()).select_from(Asset).where(Asset.parent_id == asset.id),
        select(func.count()).select_from(Inspection).where(Inspection.asset_id == asset.id),
        select(func.count())
        .select_from(ProcessMeasurement)
        .where(ProcessMeasurement.asset_id == asset.id),
        select(func.count())
        .select_from(ProductionBatch)
        .where(ProductionBatch.asset_id == asset.id),
        select(func.count())
        .select_from(MaintenanceRecord)
        .where(MaintenanceRecord.asset_id == asset.id),
        select(func.count()).select_from(AIModel).where(AIModel.asset_id == asset.id),
        select(func.count())
        .select_from(ProcessFingerprint)
        .where(ProcessFingerprint.asset_id == asset.id),
    )
    for query in dependency_checks:
        if (session.scalar(query) or 0) > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Asset cannot be deleted while dependent records exist",
            )

    asset_id = asset.id
    try:
        session.delete(asset)
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="asset.deleted",
                target_id=asset_id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Asset cannot be deleted while dependent records exist",
        ) from exc
    return {"status": "deleted", "external_id": external_id}


@router.get("/products", response_model=list[ProductRead])
def list_products(
    session: SessionDep, principal: ProductsReadDep
) -> list[Product]:
    tenant_id = principal.tenant_id
    return list(
        session.scalars(
            select(Product)
            .where(Product.tenant_id == tenant_id)
            .order_by(
                Product.product_code.asc(), Product.variant_code.asc(), Product.revision.asc()
            )
        )
    )


@router.post("/products", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate, session: SessionDep, principal: ProductsWriteDep
) -> Product:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    effective_from = (
        _as_utc(payload.effective_from) if payload.effective_from else datetime.now(UTC)
    )
    effective_to = _as_utc(payload.effective_to) if payload.effective_to else None

    existing = session.scalars(
        select(Product).where(
            Product.tenant_id == tenant_id,
            Product.product_code == payload.product_code,
            Product.variant_code == payload.variant_code,
            Product.status == "active",
        )
    ).all()
    for row in existing:
        if row.revision == payload.revision:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Product variant revision already exists",
            )
        if _windows_overlap(effective_from, effective_to, row.effective_from, row.effective_to):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Effective window overlaps an existing active revision of this product variant"
                ),
            )

    product = Product(
        tenant_id=tenant_id,
        product_code=payload.product_code,
        variant_code=payload.variant_code,
        revision=payload.revision,
        name=payload.name,
        status="active",
        effective_from=effective_from,
        effective_to=effective_to,
    )
    session.add(product)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="product.created",
                target_id=product.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Product variant revision already exists",
        ) from exc
    session.refresh(product)
    return product


@router.get("/products/{product_id}/components", response_model=list[ComponentRead])
def list_components(
    product_id: str, session: SessionDep, principal: ProductsReadDep
) -> list[Component]:
    tenant_id = principal.tenant_id
    product = session.scalar(
        select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id)
    )
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return list(
        session.scalars(
            select(Component)
            .where(Component.tenant_id == tenant_id, Component.product_id == product.id)
            .order_by(Component.component_code.asc(), Component.revision.asc())
        )
    )


@router.post(
    "/products/{product_id}/components",
    response_model=ComponentRead,
    status_code=status.HTTP_201_CREATED,
)
def create_component(
    product_id: str,
    payload: ComponentCreate,
    session: SessionDep,
    principal: ProductsWriteDep,
) -> Component:
    tenant_id = principal.tenant_id
    product = session.scalar(
        select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id)
    )
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    effective_from = (
        _as_utc(payload.effective_from) if payload.effective_from else datetime.now(UTC)
    )
    effective_to = _as_utc(payload.effective_to) if payload.effective_to else None

    existing = session.scalars(
        select(Component).where(
            Component.tenant_id == tenant_id,
            Component.product_id == product.id,
            Component.component_code == payload.component_code,
            Component.status == "active",
        )
    ).all()
    for row in existing:
        if row.revision == payload.revision:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Component revision already exists for this product",
            )
        if _windows_overlap(effective_from, effective_to, row.effective_from, row.effective_to):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Effective window overlaps an existing active component revision",
            )

    component = Component(
        tenant_id=tenant_id,
        product_id=product.id,
        component_code=payload.component_code,
        name=payload.name,
        revision=payload.revision,
        status="active",
        effective_from=effective_from,
        effective_to=effective_to,
    )
    session.add(component)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="component.created",
                target_id=component.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Component revision already exists for this product",
        ) from exc
    session.refresh(component)
    return component


@router.get("/batches", response_model=list[BatchRead])
def list_batches(
    session: SessionDep,
    principal: ProductsReadDep,
    asset_external_id: str | None = Query(default=None, min_length=1, max_length=100),
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[ProductionBatch]:
    tenant_id = principal.tenant_id
    query = select(ProductionBatch).where(ProductionBatch.tenant_id == tenant_id)
    if asset_external_id is not None:
        query = query.where(
            ProductionBatch.asset_id.in_(
                select(Asset.id).where(
                    Asset.tenant_id == tenant_id, Asset.external_id == asset_external_id
                )
            )
        )
    if status_filter is not None:
        query = query.where(ProductionBatch.status == status_filter)
    return list(session.scalars(query.order_by(ProductionBatch.started_at.desc())))


@router.post("/batches", response_model=BatchRead, status_code=status.HTTP_201_CREATED)
def create_batch(
    payload: BatchCreate, session: SessionDep, principal: ProductsWriteDep
) -> ProductionBatch:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    asset = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id, Asset.external_id == payload.asset_external_id
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Registered asset not found")
    if payload.product_id is not None:
        product = session.scalar(
            select(Product).where(Product.id == payload.product_id, Product.tenant_id == tenant_id)
        )
        if product is None:
            raise HTTPException(status_code=404, detail="Product not found")

    batch = ProductionBatch(
        tenant_id=tenant_id,
        asset_id=asset.id,
        product_id=payload.product_id,
        batch_code=payload.batch_code,
        source_system=payload.source_system,
        status="open",
    )
    session.add(batch)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="batch.created",
                target_id=batch.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A production batch with this code already exists",
        ) from exc
    session.refresh(batch)
    return batch


@router.post("/batches/{batch_id}/status", response_model=BatchRead)
def transition_batch_status(
    batch_id: str,
    payload: BatchStatusUpdate,
    session: SessionDep,
    principal: ProductsWriteDep,
) -> ProductionBatch:
    tenant_id = principal.tenant_id
    batch = session.scalar(
        select(ProductionBatch).where(
            ProductionBatch.id == batch_id, ProductionBatch.tenant_id == tenant_id
        )
    )
    if batch is None:
        raise HTTPException(status_code=404, detail="Production batch not found")
    if payload.status not in _BATCH_TRANSITIONS.get(batch.status, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot transition batch from '{batch.status}' to '{payload.status}'",
        )
    batch.status = payload.status
    if payload.status in {"completed", "closed"} and batch.ended_at is None:
        batch.ended_at = datetime.now(UTC)
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action=f"batch.status.{payload.status}",
            target_id=batch.id,
        )
    )
    session.commit()
    session.refresh(batch)
    return batch


@router.get("/assets/{asset_external_id}/maintenance-records", response_model=list[MaintenanceRead])
def list_maintenance_records(
    asset_external_id: str, session: SessionDep, principal: AssetsReadDep
) -> list[MaintenanceRecord]:
    tenant_id = principal.tenant_id
    asset = session.scalar(
        select(Asset).where(Asset.tenant_id == tenant_id, Asset.external_id == asset_external_id)
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    return list(
        session.scalars(
            select(MaintenanceRecord)
            .where(MaintenanceRecord.tenant_id == tenant_id, MaintenanceRecord.asset_id == asset.id)
            .order_by(MaintenanceRecord.occurred_at.desc())
        )
    )


@router.post(
    "/assets/{asset_external_id}/maintenance-records",
    response_model=MaintenanceRead,
    status_code=status.HTTP_201_CREATED,
)
def create_maintenance_record(
    asset_external_id: str,
    payload: MaintenanceCreate,
    session: SessionDep,
    principal: MaintenanceWriteDep,
) -> MaintenanceRecord:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    asset = session.scalar(
        select(Asset).where(Asset.tenant_id == tenant_id, Asset.external_id == asset_external_id)
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")

    occurred_at = _as_utc(payload.occurred_at)
    ended_at = _as_utc(payload.ended_at) if payload.ended_at else None
    if ended_at is not None and ended_at < occurred_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="ended_at must not precede occurred_at",
        )

    existing = session.scalar(
        select(MaintenanceRecord).where(
            MaintenanceRecord.tenant_id == tenant_id,
            MaintenanceRecord.asset_id == asset.id,
            MaintenanceRecord.source_system == payload.source_system,
            MaintenanceRecord.source_id == payload.source_id,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A maintenance record with this source identity already exists for the asset",
        )

    record = MaintenanceRecord(
        tenant_id=tenant_id,
        asset_id=asset.id,
        source_system=payload.source_system,
        source_id=payload.source_id,
        category=payload.category,
        summary=payload.summary,
        occurred_at=occurred_at,
        ended_at=ended_at,
    )
    session.add(record)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="maintenance.recorded",
                target_id=record.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A maintenance record with this source identity already exists for the asset",
        ) from exc
    session.refresh(record)
    return record


def _terminal_read(term: ZoneTerminal, zone_ext: str) -> ZoneTerminalRead:
    return ZoneTerminalRead(
        id=term.id,
        zone_asset_id=term.zone_asset_id,
        zone_external_id=zone_ext,
        terminal_code=term.terminal_code,
        tts_voice=term.tts_voice,
        tts_rate=term.tts_rate,
        qe_emails=json.loads(term.qe_emails_json),
        maint_emails=json.loads(term.maint_emails_json),
        ws_connected=term.ws_connected,
        last_heartbeat_at=term.last_heartbeat_at,
        created_at=term.created_at,
    )


@router.get("/terminals", response_model=list[ZoneTerminalRead])
def list_zone_terminals(
    session: SessionDep, principal: StreamsReadDep
) -> list[ZoneTerminalRead]:
    rows = session.scalars(
        select(ZoneTerminal)
        .where(ZoneTerminal.tenant_id == principal.tenant_id)
        .order_by(ZoneTerminal.terminal_code.asc())
    ).all()
    zone_map = {
        a.id: a.external_id
        for a in session.scalars(select(Asset).where(Asset.tenant_id == principal.tenant_id)).all()
    }
    return [_terminal_read(row, zone_map.get(row.zone_asset_id, "ZONE-DEFAULT")) for row in rows]


@router.post("/terminals", response_model=ZoneTerminalRead, status_code=status.HTTP_201_CREATED)
def create_zone_terminal(
    payload: ZoneTerminalCreate,
    session: SessionDep,
    principal: TerminalsManageDep,
) -> ZoneTerminalRead:
    tenant_id = principal.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    zone = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id,
            Asset.external_id == payload.zone_external_id,
        )
    )
    if zone is None:
        raise HTTPException(status_code=404, detail="Target zone asset was not found")
    term = ZoneTerminal(
        tenant_id=tenant_id,
        zone_asset_id=zone.id,
        terminal_code=payload.terminal_code,
        tts_voice=payload.tts_voice,
        tts_rate=payload.tts_rate,
        qe_emails_json=json.dumps(payload.qe_emails),
        maint_emails_json=json.dumps(payload.maint_emails),
    )
    session.add(term)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="terminal.configured",
                target_id=term.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Terminal code already exists in tenant",
        ) from exc
    session.refresh(term)
    return _terminal_read(term, zone.external_id)


@router.post("/terminals/{terminal_id}/test-pa")
def test_zone_terminal_pa(
    terminal_id: str,
    background_tasks: BackgroundTasks,
    session: SessionDep,
    principal: TerminalsManageDep,
) -> dict[str, str]:
    term = session.scalar(
        select(ZoneTerminal).where(
            ZoneTerminal.id == terminal_id,
            ZoneTerminal.tenant_id == principal.tenant_id,
        )
    )
    if term is None:
        raise HTTPException(status_code=404, detail="Zone terminal not found")
    zone = session.get(Asset, term.zone_asset_id)
    zone_ext = zone.external_id if zone is not None else "ZONE-DEFAULT"
    payload = {
        "event_type": "PA_TEST_CHIME",
        "zone_id": zone_ext,
        "terminal_code": term.terminal_code,
        "tts_announcement": (
            f"Attention Zone {zone_ext}. ForgeSight PA audio verification check complete."
        ),
        "severity": "INFO",
    }
    background_tasks.add_task(
        ZONE_WS_MANAGER.broadcast_zone, principal.tenant_id, zone_ext, payload
    )
    session.add(
        AuditEvent(
            tenant_id=principal.tenant_id,
            actor=principal.actor,
            action="terminal.tested",
            target_id=term.id,
        )
    )
    session.commit()
    return {"status": "dispatched", "zone_external_id": zone_ext}
