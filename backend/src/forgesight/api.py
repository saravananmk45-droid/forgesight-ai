"""Versioned HTTP API for ForgeSight AI."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any, cast

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from forgesight.config import Settings, get_settings
from forgesight.db import Base, create_session_factory
from forgesight.ml.baseline import BaselineModel
from forgesight.models import (
    AdaptiveInspectionPlan,
    AIModel,
    AlertEvent,
    Approval,
    Asset,
    AuditEvent,
    CameraStream,
    Component,
    Dataset,
    DatasetVersion,
    ExternalIdentity,
    GeminiAnalysis,
    Inspection,
    InvestigationPacket,
    MaintenanceRecord,
    MediaArtifact,
    ModelVersion,
    Notification,
    NotificationDelivery,
    Permission,
    Prediction,
    ProcessFingerprint,
    ProcessMeasurement,
    ProcessMeasurementAssociation,
    Product,
    ProductionBatch,
    QualityForecast,
    QualityMemoryEntry,
    Review,
    RevokedSession,
    Role,
    RolePermission,
    SimulationRun,
    Tenant,
    UserAccount,
    UserRoleAssignment,
    Workflow,
    WorkflowExecution,
    ZoneTerminal,
)
from forgesight.oidc import JWKSCache
from forgesight.routers import (
    admin_users,
    alerts,
    assets,
    auth,
    governance,
    inspections,
    intelligence,
    measurements,
    streams,
    workflows,
)
from forgesight.security import CSRF_COOKIE_NAME, LoginRateLimiter
from forgesight.services.bootstrap_seed import seed_root_super_admin

# Register all ORM table definitions on Base.metadata.
REGISTERED_MODELS: tuple[type[Base], ...] = (
    AdaptiveInspectionPlan,
    AIModel,
    AlertEvent,
    Approval,
    Asset,
    AuditEvent,
    CameraStream,
    Component,
    Dataset,
    DatasetVersion,
    ExternalIdentity,
    GeminiAnalysis,
    Inspection,
    InvestigationPacket,
    MaintenanceRecord,
    MediaArtifact,
    ModelVersion,
    Notification,
    NotificationDelivery,
    Permission,
    Prediction,
    ProcessFingerprint,
    ProcessMeasurement,
    ProcessMeasurementAssociation,
    Product,
    ProductionBatch,
    QualityForecast,
    QualityMemoryEntry,
    Review,
    RevokedSession,
    Role,
    RolePermission,
    SimulationRun,
    Tenant,
    UserAccount,
    UserRoleAssignment,
    Workflow,
    WorkflowExecution,
    ZoneTerminal,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings: Settings = app.state.settings
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    session_factory = create_session_factory(settings)
    bind = session_factory.kw["bind"]
    if settings.auto_create_schema:
        Base.metadata.create_all(bind=bind)
    try:
        inspector = inspect(bind)
        if not inspector.has_table("assets"):
            logger.warning(
                "Database schema is not initialized; run 'alembic upgrade head' before traffic"
            )
        elif inspector.has_table("user_accounts") and inspector.has_table("tenants"):
            with session_factory.begin() as seed_session:
                seed_root_super_admin(seed_session, settings)
    except SQLAlchemyError:
        logger.warning("Could not inspect or seed database schema during startup")
    app.state.session_factory = session_factory
    app.state.model = BaselineModel(settings.model_path)
    yield
    bind.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    configured_settings = settings or get_settings()
    app = FastAPI(
        title="ForgeSight AI",
        version="0.2.0",
        description="Advisory industrial visual intelligence platform",
        debug=configured_settings.app_debug,
        lifespan=lifespan,
    )
    app.state.settings = configured_settings
    app.state.rate_limiter = LoginRateLimiter()
    app.state.jwks_cache = JWKSCache()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app.state.settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-ForgeSight-CSRF", "Authorization"],
    )

    api_router = APIRouter(prefix="/api/v1")
    api_router.include_router(auth.router)
    api_router.include_router(admin_users.router)
    api_router.include_router(assets.router)
    api_router.include_router(streams.router)
    api_router.include_router(alerts.router)
    api_router.include_router(measurements.router)
    api_router.include_router(inspections.router)
    api_router.include_router(governance.router)
    api_router.include_router(workflows.router)
    api_router.include_router(intelligence.router)
    app.include_router(api_router)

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
        documented_errors: dict[tuple[str, str], dict[str, str]] = {
            ("/api/v1/health", "get"): {
                "503": "Database health check failed",
            },
            ("/api/v1/auth/login", "post"): {
                "401": "Credentials are invalid or user account is inactive",
                "403": "Local login is disabled when AUTH_MODE=keycloak",
                "429": "Too many failed authentication attempts",
                "503": "Authentication state could not be persisted",
            },
            ("/api/v1/auth/register", "post"): {
                "403": "Public self-registration is disabled in OTP/Keycloak mode",
                "409": "Employee ID or work email already exists",
            },
            ("/api/v1/auth/otp/request", "post"): {
                "401": "Invalid email or password",
                "422": "Invalid work email or password payload",
                "423": "Account locked due to failed attempts",
                "429": "Resend cooldown or rate limit active",
                "503": "SMTP delivery unavailable in production",
            },
            ("/api/v1/auth/login-otp/request", "post"): {
                "401": "Invalid email or password",
                "422": "Invalid work email or password payload",
                "423": "Account locked due to failed attempts",
                "429": "Resend cooldown or rate limit active",
                "503": "SMTP delivery unavailable in production",
            },
            ("/api/v1/auth/otp/resend", "post"): {
                "400": "Verification challenge replaced or invalidated",
                "401": "No active verification challenge found",
                "404": "Verification challenge not found",
                "423": "Account locked",
                "429": "Resend cooldown active",
                "503": "SMTP delivery unavailable in production",
            },
            ("/api/v1/auth/login-otp/resend", "post"): {
                "400": "Verification challenge replaced or invalidated",
                "401": "No active verification challenge found",
                "404": "Verification challenge not found",
                "423": "Account locked",
                "429": "Resend cooldown active",
                "503": "SMTP delivery unavailable in production",
            },
            ("/api/v1/auth/otp/verify", "post"): {
                "401": "Incorrect, expired, or consumed OTP code",
                "403": "Account no longer provisioned",
                "422": "OTP must be 6 digits",
                "423": "Account locked after max failed attempts",
            },
            ("/api/v1/auth/login-otp/verify", "post"): {
                "401": "Incorrect, expired, or consumed OTP code",
                "403": "Account no longer provisioned",
                "422": "OTP must be 6 digits",
                "423": "Account locked after max failed attempts",
            },
            ("/api/v1/users/me/profile", "patch"): {
                "404": "Provisioned user profile could not be resolved",
                "422": "Invalid profile fields",
            },
            ("/api/v1/admin/users", "post"): {
                "409": "User with email already exists in tenant",
                "422": "Unsupported role or validation error",
            },
            ("/api/v1/admin/users/{user_id}/sync-keycloak", "post"): {
                "404": "User not found",
            },
            ("/api/v1/auth/oidc/session", "post"): {
                "401": "Bearer token is missing, invalid, expired, or revoked",
                "403": "OIDC disabled, unverified email, unmapped role, or unauthorized tenant",
                "429": "Too many failed OIDC authentication attempts",
                "503": "Keycloak JWKS or authentication database is unavailable",
            },
            ("/api/v1/auth/login/start", "post"): {
                "401": "Invalid email or password",
                "403": (
                    "Auth mode disabled, unverified email, or missing Super Admin role for /admin"
                ),
                "423": "Account locked due to failed login or OTP attempts",
                "429": "Too many login attempts or OTP resend cooldown active",
                "503": "Keycloak credential service or SMTP delivery is unavailable",
            },
            ("/api/v1/auth/login/resend-otp", "post"): {
                "400": "Challenge was replaced or invalidated",
                "403": "Keycloak Email OTP mode is disabled",
                "404": "Verification challenge was not found or expired",
                "423": "Account OTP authentication is locked",
                "429": "Resend cooldown active",
                "503": "SMTP delivery is unavailable",
            },
            ("/api/v1/auth/login/verify-otp", "post"): {
                "401": "Incorrect, expired, or already-used OTP code",
                "403": "Keycloak Email OTP mode disabled or missing Super Admin role for /admin",
                "423": "Maximum OTP attempts exceeded; account locked",
                "503": "Authentication database is unavailable",
            },
            ("/api/v1/auth/otp-lockouts/{email}/unlock", "post"): {
                "404": "No OTP lockout record found for that account",
            },
            ("/api/v1/users", "post"): {
                "409": "Username or email already exists in the tenant",
            },
            ("/api/v1/users/{user_id}/status", "post"): {
                "404": "User was not found",
            },
            ("/api/v1/tenants", "post"): {
                "409": "Tenant ID or name already exists",
            },
            ("/api/v1/admin/tenants/{tenant_id}/summary", "get"): {
                "404": "Tenant was not found",
            },
            ("/api/v1/assets", "post"): {
                "409": "An asset with this scoped identifier already exists",
            },
            ("/api/v1/assets/{external_id}", "delete"): {
                "404": "Registered asset was not found",
                "409": "Asset has dependent records",
            },
            ("/api/v1/products", "post"): {
                "409": "Product revision or effective window conflicts",
            },
            ("/api/v1/products/{product_id}/components", "get"): {
                "404": "Product was not found",
            },
            ("/api/v1/products/{product_id}/components", "post"): {
                "404": "Product was not found",
                "409": "Component revision or effective window conflicts",
            },
            ("/api/v1/batches", "post"): {
                "404": "Asset or product was not found",
                "409": "Production batch code already exists",
            },
            ("/api/v1/batches/{batch_id}/status", "post"): {
                "404": "Production batch was not found",
                "409": "Batch status transition is invalid",
            },
            ("/api/v1/assets/{asset_external_id}/maintenance-records", "get"): {
                "404": "Registered asset was not found",
            },
            ("/api/v1/assets/{asset_external_id}/maintenance-records", "post"): {
                "404": "Registered asset was not found",
                "409": "Maintenance source identity already exists for the asset",
            },
            ("/api/v1/inspections/{inspection_id}", "get"): {
                "404": "Inspection was not found",
            },
            ("/api/v1/inspections/{inspection_id}/image", "get"): {
                "404": "Inspection or stored image was not found",
            },
            ("/api/v1/inspections/{inspection_id}/reviews", "get"): {
                "404": "Inspection was not found",
            },
            ("/api/v1/inspections/{inspection_id}/reviews", "post"): {
                "404": "Inspection was not found",
            },
            ("/api/v1/datasets", "post"): {
                "409": "Dataset name already exists in tenant",
            },
            ("/api/v1/datasets/{dataset_id}/versions", "get"): {
                "404": "Dataset was not found",
            },
            ("/api/v1/datasets/{dataset_id}/versions", "post"): {
                "404": "Dataset was not found",
                "409": "Dataset version already exists",
            },
            ("/api/v1/models", "post"): {
                "404": "Scoped asset was not found",
                "409": "Model name already exists in tenant",
            },
            ("/api/v1/models/{model_id}/versions", "get"): {
                "404": "AI model was not found",
            },
            ("/api/v1/models/{model_id}/versions", "post"): {
                "404": "AI model or dataset version was not found",
                "409": "Model version already exists",
            },
            ("/api/v1/models/{model_id}/versions/{version_id}/transition", "post"): {
                "404": "Model version or approval was not found",
                "409": "Invalid lifecycle transition or approval mismatch",
            },
            ("/api/v1/approvals/{approval_id}/decide", "post"): {
                "404": "Approval request was not found",
                "409": "Approval state, hash, or expiration conflict",
            },
            ("/api/v1/workflows", "post"): {
                "409": "Workflow name already exists in tenant",
            },
            ("/api/v1/workflow-executions", "post"): {
                "404": "Workflow definition or assignee user was not found",
            },
            ("/api/v1/workflow-executions/{execution_id}/transition", "post"): {
                "404": "Workflow execution or assignee user was not found",
                "409": "Invalid workflow state transition",
            },
            ("/api/v1/notifications/{notification_id}/acknowledge", "post"): {
                "404": "Notification was not found",
            },
            ("/api/v1/intelligence/fingerprints", "post"): {
                "404": "Registered asset was not found",
                "409": "Fingerprint version already exists for this scope",
            },
            ("/api/v1/intelligence/fingerprints/{fingerprint_id}/approve", "post"): {
                "404": "Process fingerprint was not found",
                "409": "Fingerprint is not in draft status",
            },
            ("/api/v1/intelligence/forecasts", "post"): {
                "404": "Registered asset was not found",
            },
            ("/api/v1/intelligence/investigations", "post"): {
                "404": "Inspection was not found",
            },
            ("/api/v1/intelligence/adaptive-plans", "post"): {
                "404": "Registered asset was not found",
            },
            ("/api/v1/intelligence/adaptive-plans/{plan_id}/approve", "post"): {
                "404": "Adaptive inspection plan was not found",
                "409": "Plan was already decided",
            },
            ("/api/v1/intelligence/quality-memory", "post"): {
                "404": "Inspection or human review was not found",
            },
            ("/api/v1/intelligence/quality-memory/{entry_id}/adjudicate", "post"): {
                "404": "Quality memory entry or dataset version was not found",
            },
            ("/api/v1/intelligence/simulations", "post"): {
                "404": "Registered asset was not found",
            },
            ("/api/v1/terminals", "post"): {
                "404": "Target zone asset was not found",
                "409": "Terminal code already exists in tenant",
            },
            ("/api/v1/terminals/{terminal_id}/test-pa", "post"): {
                "404": "Zone terminal was not found",
            },
            ("/api/v1/streams", "post"): {
                "404": "Target machine asset was not found",
            },
            ("/api/v1/streams/{stream_id}", "patch"): {
                "404": "Camera stream was not found",
            },
            ("/api/v1/streams/{stream_id}/probe", "post"): {
                "404": "Camera stream was not found",
            },
            ("/api/v1/streams/{stream_id}/preview", "get"): {
                "404": "Camera stream was not found",
            },
            ("/api/v1/streams/{stream_id}/simulate-detection", "post"): {
                "404": "Camera stream or machine asset was not found",
            },
            ("/api/v1/inspections/videos", "post"): {
                "404": "Registered asset was not found",
                "413": "Video is empty or exceeds the configured size limit",
                "415": "Unsupported video format or container",
            },
            ("/api/v1/inspections/{inspection_id}/artifacts", "get"): {
                "404": "Inspection was not found",
            },
            ("/api/v1/inspections/{inspection_id}/artifacts/{artifact_id}", "get"): {
                "404": "Artifact or stored bytes were not found",
            },
            ("/api/v1/inspections/{inspection_id}/gemini-analysis", "get"): {
                "404": "Gemini analysis was not found for inspection",
            },
            ("/api/v1/alerts/{alert_id}/acknowledge", "post"): {
                "404": "Alert event was not found",
                "409": "Alert is already resolved",
            },
            ("/api/v1/alerts/{alert_id}/resolve", "post"): {
                "404": "Alert event was not found",
                "409": "Alert is already resolved",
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
                responses.setdefault(
                    "403",
                    {
                        "description": "Insufficient permissions, origin mismatch, or CSRF error",
                        "content": {"application/json": {"schema": error_schema}},
                    },
                )
                if method in {"post", "put", "patch", "delete"}:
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


_cached_app: FastAPI | None = None


def get_app() -> FastAPI:
    """Lazily instantiate the default FastAPI application on first ASGI lookup."""
    global _cached_app
    if _cached_app is None:
        _cached_app = create_app()
    return _cached_app


def __getattr__(name: str) -> Any:
    if name == "app":
        return get_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
