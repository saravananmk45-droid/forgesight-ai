"""Versioned HTTP API for the ForgeSight M1 advisory prototype."""

import hashlib
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from sqlalchemy import Select, asc, delete, desc, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from forgesight.config import Settings, get_settings
from forgesight.db import Base, create_session_factory, get_session
from forgesight.ml.baseline import BaselineModel
from forgesight.models import (
    Asset,
    AuditEvent,
    Inspection,
    Prediction,
    ProcessMeasurement,
    ProcessMeasurementAssociation,
    Review,
    RevokedSession,
)
from forgesight.schemas import (
    AssetCreate,
    AssetRead,
    InspectionRead,
    InspectionSummaryRead,
    LoginRequest,
    PredictionRead,
    ProcessMeasurementAssociationCreate,
    ProcessMeasurementAssociationRead,
    ProcessMeasurementAssociationRetraction,
    ProcessMeasurementCreate,
    ProcessMeasurementRead,
    ReviewCreate,
    ReviewRead,
)
from forgesight.security import (
    COOKIE_NAME,
    CSRF_COOKIE_NAME,
    issue_session,
    require_session,
    verify_secret,
)

# Register table definitions before create_all is called.
_ = (
    Asset,
    AuditEvent,
    Inspection,
    Prediction,
    ProcessMeasurement,
    ProcessMeasurementAssociation,
    Review,
    RevokedSession,
)

router = APIRouter(prefix="/api/v1")
logger = logging.getLogger(__name__)
SessionDep = Annotated[Session, Depends(get_session)]
AuthDep = Annotated[str, Depends(require_session)]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    session_factory = create_session_factory(settings)
    bind = session_factory.kw["bind"]
    Base.metadata.create_all(bind=bind)
    app.state.session_factory = session_factory
    app.state.model = BaselineModel(settings.model_path)
    yield
    bind.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    configured_settings = settings or get_settings()
    app = FastAPI(
        title="ForgeSight AI",
        version="0.1.0",
        description="Advisory industrial visual intelligence prototype",
        debug=configured_settings.app_debug,
        lifespan=lifespan,
    )
    app.state.settings = configured_settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app.state.settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-ForgeSight-CSRF"],
    )
    app.include_router(router)

    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        error_schema = {
            "type": "object",
            "properties": {"detail": {"type": "string"}},
            "required": ["detail"],
        }
        documented_errors = {
            ("/api/v1/health", "get"): {
                "503": "Database health check failed",
            },
            ("/api/v1/auth/login", "post"): {
                "401": "API key is invalid",
                "503": "Authentication state could not be persisted",
            },
            ("/api/v1/assets", "post"): {
                "409": "An asset with this scoped identifier already exists",
            },
            ("/api/v1/inspections/{inspection_id}", "get"): {
                "404": "Inspection was not found",
            },
            ("/api/v1/inspections/{inspection_id}/image", "get"): {
                "404": "Inspection or stored image was not found",
            },
            ("/api/v1/inspections/{inspection_id}/reviews", "post"): {
                "404": "Inspection was not found",
            },
        }
        paths = schema.get("paths", {})
        for path, path_item in paths.items():
            for method, operation in path_item.items():
                if method not in {"get", "post", "put", "patch", "delete"}:
                    continue
                responses = operation.setdefault("responses", {})
                for code, description in documented_errors.get((path, method), {}).items():
                    responses.setdefault(
                        code,
                        {
                            "description": description,
                            "content": {"application/json": {"schema": error_schema}},
                        },
                    )
                if not operation.get("security"):
                    continue
                responses.setdefault(
                    "401",
                    {
                        "description": "Session cookie is missing, invalid or expired",
                        "content": {"application/json": {"schema": error_schema}},
                    },
                )
                responses.setdefault(
                    "503",
                    {
                        "description": "Session validation or logout persistence is unavailable",
                        "content": {"application/json": {"schema": error_schema}},
                    },
                )
                if method in {"post", "put", "patch", "delete"}:
                    responses.setdefault(
                        "403",
                        {
                            "description": "Request origin or CSRF validation failed",
                            "content": {"application/json": {"schema": error_schema}},
                        },
                    )
                    parameters = operation.setdefault("parameters", [])
                    documented_parameters = {
                        (parameter.get("name"), parameter.get("in"))
                        for parameter in parameters
                    }
                    for name, location, description in (
                        (
                            CSRF_COOKIE_NAME,
                            "cookie",
                            "CSRF token paired with the signed session cookie",
                        ),
                        (
                            "X-ForgeSight-CSRF",
                            "header",
                            "Must match the session-bound CSRF cookie",
                        ),
                    ):
                        if (name, location) not in documented_parameters:
                            parameters.append(
                                {
                                    "name": name,
                                    "in": location,
                                    "required": True,
                                    "description": description,
                                    "schema": {"type": "string"},
                                }
                            )
        app.openapi_schema = schema
        return schema

    cast(Any, app).openapi = custom_openapi
    return app


@router.get("/health")
def health(request: Request, session: SessionDep) -> dict[str, str]:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.exception("Health check database query failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from exc
    return {
        "status": "ok",
        "service": "forgesight-api",
        "environment": request.app.state.settings.app_env,
    }


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, str]:
    settings: Settings = request.app.state.settings
    if not verify_secret(payload.api_key, settings):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    try:
        with request.app.state.session_factory.begin() as session:
            session.execute(
                delete(RevokedSession).where(RevokedSession.expires_at <= datetime.now(UTC))
            )
            session.add(
                AuditEvent(
                    tenant_id=settings.tenant_id,
                    actor="local-operator",
                    action="auth.login",
                    target_id="local-session",
                )
            )
    except SQLAlchemyError as exc:
        logger.exception("Could not persist login audit or prune expired session markers")
        raise HTTPException(
            status_code=503, detail="Authentication service is temporarily unavailable"
        ) from exc
    session_token, csrf_token = issue_session(settings)
    response.set_cookie(
        key=COOKIE_NAME,
        value=session_token,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="strict",
        max_age=8 * 60 * 60,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.app_env == "production",
        samesite="strict",
        max_age=8 * 60 * 60,
        path="/",
    )
    return {"status": "authenticated"}


@router.post("/auth/logout")
def logout(
    request: Request, response: Response, session: SessionDep, actor: AuthDep
) -> dict[str, str]:
    session.add(
        RevokedSession(
            session_id=request.state.session_id,
            tenant_id=request.app.state.settings.tenant_id,
            expires_at=request.state.session_expires_at,
        )
    )
    session.add(
        AuditEvent(
            tenant_id=request.app.state.settings.tenant_id,
            actor=actor,
            action="auth.logout",
            target_id="local-session",
        )
    )
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        try:
            existing_revocation = session.get(RevokedSession, request.state.session_id)
        except SQLAlchemyError as lookup_error:
            raise HTTPException(
                status_code=503, detail="Logout state could not be confirmed; retry"
            ) from lookup_error
        if (
            existing_revocation is None
            or existing_revocation.tenant_id != request.app.state.settings.tenant_id
        ):
            raise HTTPException(
                status_code=503, detail="Logout state could not be confirmed; retry"
            ) from exc
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(
            status_code=503, detail="Logout could not be persisted; retry"
        ) from exc
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/", httponly=False, samesite="strict")
    return {"status": "logged_out"}


@router.get("/auth/session")
def session_status(request: Request, actor: AuthDep) -> dict[str, str]:
    return {
        "status": "authenticated",
        "actor": actor,
        "tenant_id": request.app.state.settings.tenant_id,
    }


@router.get("/model")
def model_status(request: Request, _actor: AuthDep) -> dict[str, object]:
    metadata = request.app.state.model.metadata()
    if metadata is None:
        return {
            "available": False,
            "status": "not_configured",
            "intended_use": "No model is active; observations remain not evaluated.",
        }
    return {"available": True, "status": "advisory_only", "metadata": metadata}


@router.post("/assets", response_model=AssetRead, status_code=status.HTTP_201_CREATED)
def create_asset(
    payload: AssetCreate, request: Request, session: SessionDep, _actor: AuthDep
) -> Asset:
    settings: Settings = request.app.state.settings
    asset = Asset(tenant_id=settings.tenant_id, **payload.model_dump())
    session.add(asset)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=settings.tenant_id,
                actor="local-operator",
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
def list_assets(request: Request, session: SessionDep, _actor: AuthDep) -> list[Asset]:
    tenant_id = request.app.state.settings.tenant_id
    return list(
        session.scalars(select(Asset).where(Asset.tenant_id == tenant_id).order_by(Asset.name))
    )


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
    _actor: AuthDep,
) -> ProcessMeasurementRead:
    tenant_id = request.app.state.settings.tenant_id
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
                actor="local-operator",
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


@router.get(
    "/assets/{asset_external_id}/measurements",
    response_model=list[ProcessMeasurementRead],
    responses={404: {"description": "Registered asset was not found"}},
)
def list_process_measurements(
    asset_external_id: str,
    request: Request,
    session: SessionDep,
    _actor: AuthDep,
    limit: int = 100,
) -> list[ProcessMeasurementRead]:
    tenant_id = request.app.state.settings.tenant_id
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


@router.get(
    "/inspections/{inspection_id}/measurement-associations",
    response_model=list[ProcessMeasurementAssociationRead],
    responses={404: {"description": "Inspection was not found"}},
)
def list_measurement_associations(
    inspection_id: str,
    request: Request,
    session: SessionDep,
    _actor: AuthDep,
) -> list[ProcessMeasurementAssociationRead]:
    tenant_id = request.app.state.settings.tenant_id
    inspection = session.scalar(
        select(Inspection).where(
            Inspection.id == inspection_id, Inspection.tenant_id == tenant_id
        )
    )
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
    actor: AuthDep,
) -> ProcessMeasurementAssociationRead:
    tenant_id = request.app.state.settings.tenant_id
    inspection = session.scalar(
        select(Inspection).where(
            Inspection.id == inspection_id, Inspection.tenant_id == tenant_id
        )
    )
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
        actor=actor,
    )
    session.add(association)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=actor,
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
    actor: AuthDep,
) -> ProcessMeasurementAssociationRead:
    tenant_id = request.app.state.settings.tenant_id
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
        .where(
            ProcessMeasurementAssociation.id == association_id,
            ProcessMeasurementAssociation.inspection_id == inspection_id,
            ProcessMeasurementAssociation.tenant_id == tenant_id,
            Inspection.tenant_id == tenant_id,
            ProcessMeasurement.tenant_id == tenant_id,
        )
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
                retracted_by=actor,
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
                actor=actor,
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


def _inspection_response(inspection: Inspection) -> InspectionRead:
    asset_external_id = inspection.asset.external_id
    prediction = None
    if inspection.prediction:
        row = inspection.prediction
        evidence = json.loads(row.evidence_json) if row.evidence_json else []
        prediction = PredictionRead(
            status=row.status,
            model_version=None if row.model_version == "none" else row.model_version,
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
    session: SessionDep,
    _actor: AuthDep,
    asset_external_id: Annotated[str, Form(min_length=1, max_length=100)],
    source_id: Annotated[str, Form(min_length=1, max_length=200)],
    product_code: Annotated[str, Form(min_length=1, max_length=100)],
    batch_id: Annotated[str, Form(min_length=1, max_length=100)],
    image: Annotated[UploadFile, File()],
) -> InspectionRead:
    settings: Settings = request.app.state.settings
    asset = session.scalar(
        select(Asset).where(
            Asset.tenant_id == settings.tenant_id, Asset.external_id == asset_external_id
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
        from io import BytesIO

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
            Inspection.tenant_id == settings.tenant_id,
            Inspection.asset_id == asset.id,
            Inspection.source_id == source_id,
        )
    )
    if existing is not None:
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
        Path("tenants") / settings.tenant_id / "inspections" / f"{inspection_id}{extension}"
    )
    storage_root = settings.storage_path.resolve()
    absolute_path = (storage_root / relative_path).resolve()
    if storage_root not in absolute_path.parents:
        raise HTTPException(status_code=400, detail="Invalid storage path")
    absolute_path.parent.mkdir(parents=True, exist_ok=True)
    absolute_path.write_bytes(content)

    inspection = Inspection(
        id=inspection_id,
        tenant_id=settings.tenant_id,
        asset_id=asset.id,
        source_id=source_id,
        product_code=product_code,
        batch_id=batch_id,
        image_key=relative_path.as_posix(),
        image_sha256=digest,
        image_width=width,
        image_height=height,
        status="not_evaluated",
    )
    inference_error = False
    try:
        result = request.app.state.model.infer(
            absolute_path, product_code=product_code, asset_external_id=asset_external_id
        )
    except Exception:
        logger.exception("Inference failed; observation remains not evaluated")
        result = None
        inference_error = True
    if result is None:
        row_status = "inference_error" if inference_error else "not_evaluated"
        inspection.status = row_status
        metadata = request.app.state.model.metadata()
        model_version = metadata.get("model_version") if metadata else None
        prediction = Prediction(
            inspection_id=inspection_id,
            model_version=str(model_version or "none"),
            status=row_status,
        )
    else:
        inspection.status = result.status
        prediction = Prediction(
            inspection_id=inspection_id,
            model_version=result.model_version,
            status=result.status,
            score=result.score,
            threshold=result.threshold,
            evidence_json=json.dumps(result.evidence, separators=(",", ":")),
            latency_ms=result.latency_ms,
        )
    session.add(inspection)
    session.add(prediction)
    session.add(
        AuditEvent(
            tenant_id=settings.tenant_id,
            actor="local-operator",
            action="inspection.created",
            target_id=inspection_id,
        )
    )
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        absolute_path.unlink(missing_ok=True)
        existing = session.scalar(
            select(Inspection)
            .options(joinedload(Inspection.asset), joinedload(Inspection.prediction))
            .where(
                Inspection.tenant_id == settings.tenant_id,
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


def _inspection_query(
    session: Session, tenant_id: str, inspection_id: str | None = None
) -> Select[Inspection]:
    query = (
        select(Inspection)
        .options(joinedload(Inspection.asset), joinedload(Inspection.prediction))
        .where(Inspection.tenant_id == tenant_id)
    )
    if inspection_id is not None:
        query = query.where(Inspection.id == inspection_id)
    return query


@router.get("/inspections", response_model=list[InspectionRead])
def list_inspections(
    request: Request,
    response: Response,
    session: SessionDep,
    _actor: AuthDep,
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
    tenant_id = request.app.state.settings.tenant_id
    filters = [Inspection.tenant_id == tenant_id]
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
        _inspection_query(session, tenant_id)
        .where(*filters)
        .order_by(order(sort_columns[sort_by]), Inspection.id.asc())
        .offset(offset)
        .limit(limit)
    ).unique()
    return [_inspection_response(row) for row in rows]


@router.get("/inspections/summary", response_model=InspectionSummaryRead)
def inspection_summary(
    request: Request, session: SessionDep, _actor: AuthDep
) -> InspectionSummaryRead:
    rows = session.execute(
        select(Inspection.status, func.count())
        .where(Inspection.tenant_id == request.app.state.settings.tenant_id)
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
    inspection_id: str, request: Request, session: SessionDep, _actor: AuthDep
) -> InspectionRead:
    row = session.scalar(
        _inspection_query(session, request.app.state.settings.tenant_id, inspection_id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    return _inspection_response(row)


@router.get("/inspections/{inspection_id}/image")
def get_inspection_image(
    inspection_id: str, request: Request, session: SessionDep, _actor: AuthDep
) -> FileResponse:
    tenant_id = request.app.state.settings.tenant_id
    row = session.scalar(
        select(Inspection).where(Inspection.id == inspection_id, Inspection.tenant_id == tenant_id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    storage_root = request.app.state.settings.storage_path.resolve()
    path = (storage_root / Path(row.image_key)).resolve()
    if storage_root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Image is unavailable")
    return FileResponse(path, headers={"Cache-Control": "private, no-store"})


@router.post(
    "/inspections/{inspection_id}/reviews",
    response_model=ReviewRead,
    status_code=status.HTTP_201_CREATED,
)
def add_review(
    inspection_id: str, payload: ReviewCreate, request: Request, session: SessionDep, actor: AuthDep
) -> Review:
    tenant_id = request.app.state.settings.tenant_id
    inspection = session.scalar(
        select(Inspection).where(Inspection.id == inspection_id, Inspection.tenant_id == tenant_id)
    )
    if inspection is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    review = Review(
        inspection_id=inspection_id,
        reviewer=actor,
        disposition=payload.disposition,
        reason=payload.reason,
    )
    session.add(review)
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=actor,
            action=f"inspection.review.{payload.disposition}",
            target_id=inspection_id,
        )
    )
    session.commit()
    session.refresh(review)
    return review


@router.get("/audit-events")
def list_audit_events(
    request: Request, session: SessionDep, _actor: AuthDep, limit: int = 100
) -> list[dict[str, object]]:
    if not 1 <= limit <= 500:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 500")
    rows = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.tenant_id == request.app.state.settings.tenant_id)
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
    )
    return [
        {
            "id": row.id,
            "actor": row.actor,
            "action": row.action,
            "target_id": row.target_id,
            "created_at": row.created_at,
        }
        for row in rows
    ]


app = create_app()
