"""Process telemetry measurement ingestion and auditable inspection association endpoints."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Literal, cast

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import joinedload

from forgesight.models import (
    Asset,
    AuditEvent,
    Inspection,
    ProcessMeasurement,
    ProcessMeasurementAssociation,
)
from forgesight.routers.deps import (
    AssociationsWriteDep,
    InspectionsReadDep,
    MeasurementsReadDep,
    MeasurementsWriteDep,
    SessionDep,
)
from forgesight.schemas import (
    ProcessMeasurementAssociationCreate,
    ProcessMeasurementAssociationRead,
    ProcessMeasurementAssociationRetraction,
    ProcessMeasurementCreate,
    ProcessMeasurementRead,
)

router = APIRouter()
logger = logging.getLogger(__name__)


def _measurement_read(row: ProcessMeasurement, asset_external_id: str) -> ProcessMeasurementRead:
    return ProcessMeasurementRead(
        id=row.id,
        asset_external_id=asset_external_id,
        source_system=row.source_system,
        source_id=row.source_id,
        parameter=row.parameter,
        value=row.value_raw,
        unit=row.unit,
        observed_at=row.observed_at_raw,
        received_at=row.received_at,
        quality_flag=row.quality_flag,
        arrival_status=cast(Literal["in_order", "late_arrival"], row.arrival_status),
    )


def _measurement_matches(row: ProcessMeasurement, payload: ProcessMeasurementCreate) -> bool:
    return (
        row.source_system == payload.source_system
        and row.source_id == payload.source_id
        and row.parameter == payload.parameter
        and row.value_raw == payload.value
        and row.unit == payload.unit
        and row.observed_at_raw == payload.observed_at
        and row.quality_flag == payload.quality_flag
    )


def _measurement_association_read(
    row: ProcessMeasurementAssociation,
) -> ProcessMeasurementAssociationRead:
    return ProcessMeasurementAssociationRead(
        id=row.id,
        inspection_id=row.inspection_id,
        basis=cast(Literal["operator_asserted"], row.basis),
        reason=row.reason,
        actor=row.actor,
        status=cast(Literal["active", "retracted"], row.status),
        created_at=row.created_at,
        retracted_at=row.retracted_at,
        retracted_reason=row.retracted_reason,
        retracted_by=row.retracted_by,
        measurement=_measurement_read(row.measurement, row.measurement.asset.external_id),
    )


@router.post(
    "/assets/{asset_external_id}/measurements",
    response_model=ProcessMeasurementRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {
            "model": ProcessMeasurementRead,
            "description": "Exact replay returns the previously persisted measurement",
        },
        404: {"description": "Registered asset was not found"},
        409: {"description": "Source identity was reused with conflicting values"},
        503: {"description": "Transient persistence failure; retry the same source identity"},
    },
)
def create_process_measurement(
    asset_external_id: str,
    payload: ProcessMeasurementCreate,
    request: Request,
    response: Response,
    session: SessionDep,
    principal: MeasurementsWriteDep,
) -> ProcessMeasurementRead:
    tenant_id = principal.tenant_id
    asset = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id, Asset.external_id == asset_external_id
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")

    source_time = datetime.fromisoformat(
        payload.observed_at.replace("Z", "+00:00")
    ).astimezone(UTC)
    existing = session.scalar(
        select(ProcessMeasurement).where(
            ProcessMeasurement.tenant_id == tenant_id,
            ProcessMeasurement.asset_id == asset.id,
            ProcessMeasurement.source_system == payload.source_system,
            ProcessMeasurement.source_id == payload.source_id,
            ProcessMeasurement.parameter == payload.parameter,
        )
    )
    if existing is not None:
        if _measurement_matches(existing, payload):
            response.status_code = status.HTTP_200_OK
            return _measurement_read(existing, asset.external_id)
        raise HTTPException(
            status_code=409, detail="Source ID was already used for another reading"
        )

    latest_for_source = session.scalar(
        select(ProcessMeasurement)
        .where(
            ProcessMeasurement.tenant_id == tenant_id,
            ProcessMeasurement.asset_id == asset.id,
            ProcessMeasurement.source_system == payload.source_system,
            ProcessMeasurement.parameter == payload.parameter,
        )
        .order_by(ProcessMeasurement.received_at.desc())
        .limit(1)
    )
    arrival_status: Literal["in_order", "late_arrival"] = "in_order"
    if latest_for_source is not None:
        previous_time = latest_for_source.observed_at
        if previous_time.tzinfo is None:
            previous_time = previous_time.replace(tzinfo=UTC)
        if source_time < previous_time.astimezone(UTC):
            arrival_status = "late_arrival"

    row = ProcessMeasurement(
        tenant_id=tenant_id,
        asset_id=asset.id,
        source_system=payload.source_system,
        source_id=payload.source_id,
        parameter=payload.parameter,
        value_raw=payload.value,
        unit=payload.unit,
        observed_at_raw=payload.observed_at,
        observed_at=source_time,
        quality_flag=payload.quality_flag,
        arrival_status=arrival_status,
    )
    session.add(row)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="measurement.ingested",
                target_id=row.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        try:
            duplicate = session.scalar(
                select(ProcessMeasurement).where(
                    ProcessMeasurement.tenant_id == tenant_id,
                    ProcessMeasurement.asset_id == asset.id,
                    ProcessMeasurement.source_system == payload.source_system,
                    ProcessMeasurement.source_id == payload.source_id,
                    ProcessMeasurement.parameter == payload.parameter,
                )
            )
        except SQLAlchemyError as lookup_error:
            logger.exception("Could not verify a concurrent measurement retry")
            raise HTTPException(
                status_code=503,
                detail="Measurement outcome is unknown. Retry with the same source event identity.",
            ) from lookup_error
        if duplicate is not None and _measurement_matches(duplicate, payload):
            response.status_code = status.HTTP_200_OK
            return _measurement_read(duplicate, asset.external_id)
        raise HTTPException(
            status_code=409, detail="Source ID was already used for another reading"
        ) from exc
    except SQLAlchemyError as exc:
        session.rollback()
        try:
            duplicate = session.scalar(
                select(ProcessMeasurement).where(
                    ProcessMeasurement.tenant_id == tenant_id,
                    ProcessMeasurement.asset_id == asset.id,
                    ProcessMeasurement.source_system == payload.source_system,
                    ProcessMeasurement.source_id == payload.source_id,
                    ProcessMeasurement.parameter == payload.parameter,
                )
            )
        except SQLAlchemyError as lookup_error:
            logger.exception("Could not determine whether a measurement was persisted")
            raise HTTPException(
                status_code=503,
                detail="Measurement outcome is unknown. Retry with the same source event identity.",
            ) from lookup_error
        if duplicate is not None and _measurement_matches(duplicate, payload):
            response.status_code = status.HTTP_200_OK
            return _measurement_read(duplicate, asset.external_id)
        logger.exception("Measurement persistence failed; source event may be safely retried")
        raise HTTPException(
            status_code=503,
            detail="Measurement was not confirmed. Retry with the same source event identity.",
        ) from exc
    session.refresh(row)
    return _measurement_read(row, asset.external_id)


@router.get(
    "/assets/{asset_external_id}/measurements",
    response_model=list[ProcessMeasurementRead],
    responses={404: {"description": "Registered asset was not found"}},
)
def list_process_measurements(
    asset_external_id: str,
    request: Request,
    session: SessionDep,
    principal: MeasurementsReadDep,
    limit: int = 100,
) -> list[ProcessMeasurementRead]:
    tenant_id = principal.tenant_id
    asset = session.scalar(
        select(Asset).where(
            Asset.tenant_id == tenant_id, Asset.external_id == asset_external_id
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    rows = session.scalars(
        select(ProcessMeasurement)
        .where(ProcessMeasurement.tenant_id == tenant_id, ProcessMeasurement.asset_id == asset.id)
        .order_by(ProcessMeasurement.observed_at.desc(), ProcessMeasurement.received_at.desc())
        .limit(max(1, min(limit, 500)))
    )
    return [_measurement_read(row, asset.external_id) for row in rows]


@router.get(
    "/inspections/{inspection_id}/measurement-associations",
    response_model=list[ProcessMeasurementAssociationRead],
    responses={404: {"description": "Inspection was not found"}},
)
def list_measurement_associations(
    inspection_id: str,
    request: Request,
    session: SessionDep,
    principal: InspectionsReadDep,
) -> list[ProcessMeasurementAssociationRead]:
    tenant_id = principal.tenant_id
    insp_filters = [Inspection.id == inspection_id, Inspection.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        insp_filters.append(Inspection.owner_user_id == principal.user_id)
    inspection = session.scalar(select(Inspection).where(*insp_filters))
    if inspection is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    rows = session.scalars(
        select(ProcessMeasurementAssociation)
        .join(
            Inspection,
            Inspection.id == ProcessMeasurementAssociation.inspection_id,
        )
        .join(
            ProcessMeasurement,
            ProcessMeasurement.id == ProcessMeasurementAssociation.measurement_id,
        )
        .options(
            joinedload(ProcessMeasurementAssociation.measurement).joinedload(
                ProcessMeasurement.asset
            )
        )
        .where(
            ProcessMeasurementAssociation.tenant_id == tenant_id,
            ProcessMeasurementAssociation.inspection_id == inspection.id,
            Inspection.tenant_id == tenant_id,
            ProcessMeasurement.tenant_id == tenant_id,
        )
        .order_by(ProcessMeasurementAssociation.created_at.desc())
    )
    return [_measurement_association_read(row) for row in rows]


@router.post(
    "/inspections/{inspection_id}/measurement-associations",
    response_model=ProcessMeasurementAssociationRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {
            "model": ProcessMeasurementAssociationRead,
            "description": "Exact replay returns the existing active association",
        },
        404: {"description": "Inspection or measurement was not found"},
        409: {"description": "Association identity conflicts with its existing state"},
        503: {"description": "Transient persistence failure; retry the same association request"},
    },
)
def create_measurement_association(
    inspection_id: str,
    payload: ProcessMeasurementAssociationCreate,
    request: Request,
    response: Response,
    session: SessionDep,
    principal: AssociationsWriteDep,
) -> ProcessMeasurementAssociationRead:
    tenant_id = principal.tenant_id
    insp_filters = [Inspection.id == inspection_id, Inspection.tenant_id == tenant_id]
    if not principal.has_tenant_oversight:
        insp_filters.append(Inspection.owner_user_id == principal.user_id)
    inspection = session.scalar(select(Inspection).where(*insp_filters))
    if inspection is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    measurement = session.scalar(
        select(ProcessMeasurement)
        .options(joinedload(ProcessMeasurement.asset))
        .where(
            ProcessMeasurement.id == payload.measurement_id,
            ProcessMeasurement.tenant_id == tenant_id,
        )
    )
    if measurement is None:
        raise HTTPException(status_code=404, detail="Process measurement not found")
    if measurement.asset_id != inspection.asset_id:
        raise HTTPException(
            status_code=409, detail="Measurement and inspection must reference the same asset"
        )

    existing = session.scalar(
        select(ProcessMeasurementAssociation)
        .options(
            joinedload(ProcessMeasurementAssociation.measurement).joinedload(
                ProcessMeasurement.asset
            )
        )
        .where(
            ProcessMeasurementAssociation.tenant_id == tenant_id,
            ProcessMeasurementAssociation.inspection_id == inspection.id,
            ProcessMeasurementAssociation.measurement_id == measurement.id,
        )
    )
    if existing is not None:
        if existing.status == "active" and existing.reason == payload.reason:
            response.status_code = status.HTTP_200_OK
            return _measurement_association_read(existing)
        raise HTTPException(
            status_code=409,
            detail="This measurement already has an association record for the inspection",
        )

    association = ProcessMeasurementAssociation(
        tenant_id=tenant_id,
        inspection_id=inspection.id,
        measurement_id=measurement.id,
        measurement=measurement,
        basis="operator_asserted",
        reason=payload.reason,
        actor=principal.actor,
    )
    session.add(association)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="measurement.association.created",
                target_id=association.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        try:
            duplicate = session.scalar(
                select(ProcessMeasurementAssociation)
                .options(
                    joinedload(ProcessMeasurementAssociation.measurement).joinedload(
                        ProcessMeasurement.asset
                    )
                )
                .where(
                    ProcessMeasurementAssociation.tenant_id == tenant_id,
                    ProcessMeasurementAssociation.inspection_id == inspection.id,
                    ProcessMeasurementAssociation.measurement_id == measurement.id,
                )
            )
        except SQLAlchemyError as lookup_error:
            logger.exception("Could not verify a concurrent measurement association")
            raise HTTPException(
                status_code=503,
                detail=(
                    "Association outcome is unknown. Retry with the same inspection, "
                    "reading, and reason."
                ),
            ) from lookup_error
        if (
            duplicate is not None
            and duplicate.status == "active"
            and duplicate.reason == payload.reason
        ):
            response.status_code = status.HTTP_200_OK
            return _measurement_association_read(duplicate)
        if duplicate is not None:
            raise HTTPException(
                status_code=409, detail="Association conflicts with an existing record"
            ) from exc
        raise HTTPException(
            status_code=503,
            detail=(
                "Association was not confirmed. Retry with the same inspection, "
                "reading, and reason."
            ),
        ) from exc
    except SQLAlchemyError as exc:
        session.rollback()
        try:
            duplicate = session.scalar(
                select(ProcessMeasurementAssociation)
                .options(
                    joinedload(ProcessMeasurementAssociation.measurement).joinedload(
                        ProcessMeasurement.asset
                    )
                )
                .where(
                    ProcessMeasurementAssociation.tenant_id == tenant_id,
                    ProcessMeasurementAssociation.inspection_id == inspection.id,
                    ProcessMeasurementAssociation.measurement_id == measurement.id,
                )
            )
        except SQLAlchemyError as lookup_error:
            logger.exception("Could not determine whether an association was persisted")
            raise HTTPException(
                status_code=503,
                detail=(
                    "Association outcome is unknown. Retry with the same inspection, "
                    "reading, and reason."
                ),
            ) from lookup_error
        if (
            duplicate is not None
            and duplicate.status == "active"
            and duplicate.reason == payload.reason
        ):
            response.status_code = status.HTTP_200_OK
            return _measurement_association_read(duplicate)
        logger.exception("Measurement association persistence failed")
        raise HTTPException(
            status_code=503,
            detail=(
                "Association was not confirmed. Retry with the same inspection, "
                "reading, and reason."
            ),
        ) from exc
    session.refresh(association)
    return _measurement_association_read(association)


@router.post(
    "/inspections/{inspection_id}/measurement-associations/{association_id}/retract",
    response_model=ProcessMeasurementAssociationRead,
    responses={
        404: {"description": "Inspection or association was not found"},
        409: {"description": "Association is already retracted with a different reason"},
        503: {"description": "Transient persistence failure; retry the same retraction request"},
    },
)
def retract_measurement_association(
    inspection_id: str,
    association_id: str,
    payload: ProcessMeasurementAssociationRetraction,
    request: Request,
    response: Response,
    session: SessionDep,
    principal: AssociationsWriteDep,
) -> ProcessMeasurementAssociationRead:
    tenant_id = principal.tenant_id
    assoc_filters = [
        ProcessMeasurementAssociation.id == association_id,
        ProcessMeasurementAssociation.inspection_id == inspection_id,
        ProcessMeasurementAssociation.tenant_id == tenant_id,
        Inspection.tenant_id == tenant_id,
        ProcessMeasurement.tenant_id == tenant_id,
    ]
    if not principal.has_tenant_oversight:
        assoc_filters.append(Inspection.owner_user_id == principal.user_id)
    association = session.scalar(
        select(ProcessMeasurementAssociation)
        .join(
            Inspection,
            Inspection.id == ProcessMeasurementAssociation.inspection_id,
        )
        .join(
            ProcessMeasurement,
            ProcessMeasurement.id == ProcessMeasurementAssociation.measurement_id,
        )
        .options(
            joinedload(ProcessMeasurementAssociation.measurement).joinedload(
                ProcessMeasurement.asset
            )
        )
        .where(*assoc_filters)
    )
    if association is None:
        raise HTTPException(status_code=404, detail="Measurement association not found")
    if association.status == "retracted":
        if association.retracted_reason == payload.reason:
            response.status_code = status.HTTP_200_OK
            return _measurement_association_read(association)
        raise HTTPException(status_code=409, detail="Association is already retracted")

    retracted_at = datetime.now(UTC)
    try:
        changed_id = session.execute(
            update(ProcessMeasurementAssociation)
            .where(
                ProcessMeasurementAssociation.id == association.id,
                ProcessMeasurementAssociation.tenant_id == tenant_id,
                ProcessMeasurementAssociation.status == "active",
            )
            .values(
                status="retracted",
                retracted_at=retracted_at,
                retracted_reason=payload.reason,
                retracted_by=principal.actor,
            )
            .execution_options(synchronize_session="fetch")
            .returning(ProcessMeasurementAssociation.id)
        ).scalar_one_or_none()
        if changed_id is None:
            session.rollback()
            current = session.scalar(
                select(ProcessMeasurementAssociation)
                .options(
                    joinedload(ProcessMeasurementAssociation.measurement).joinedload(
                        ProcessMeasurement.asset
                    )
                )
                .where(
                    ProcessMeasurementAssociation.id == association.id,
                    ProcessMeasurementAssociation.tenant_id == tenant_id,
                )
            )
            if current is None:
                raise HTTPException(status_code=404, detail="Measurement association not found")
            if current.status == "retracted" and current.retracted_reason == payload.reason:
                response.status_code = status.HTTP_200_OK
                return _measurement_association_read(current)
            raise HTTPException(status_code=409, detail="Association is already retracted")
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="measurement.association.retracted",
                target_id=association.id,
            )
        )
        session.refresh(association)
        session.commit()
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        session.rollback()
        try:
            current = session.scalar(
                select(ProcessMeasurementAssociation)
                .options(
                    joinedload(ProcessMeasurementAssociation.measurement).joinedload(
                        ProcessMeasurement.asset
                    )
                )
                .where(
                    ProcessMeasurementAssociation.id == association.id,
                    ProcessMeasurementAssociation.tenant_id == tenant_id,
                )
            )
        except SQLAlchemyError as lookup_error:
            logger.exception("Could not verify a measurement association retraction")
            raise HTTPException(
                status_code=503,
                detail=(
                    "Retraction outcome is unknown. Retry with the same association ID "
                    "and reason."
                ),
            ) from lookup_error
        if current is not None and current.status == "retracted":
            if current.retracted_reason == payload.reason:
                response.status_code = status.HTTP_200_OK
                return _measurement_association_read(current)
            raise HTTPException(status_code=409, detail="Association is already retracted") from exc
        logger.exception("Measurement association retraction was not persisted")
        raise HTTPException(
            status_code=503,
            detail="Retraction was not confirmed. Retry with the same association ID and reason.",
        ) from exc
    return _measurement_association_read(association)
