"""Health, session authentication, RBAC user administration, and tenant endpoints."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import joinedload

from forgesight.config import Settings
from forgesight.models import (
    AuditEvent,
    RevokedSession,
    Role,
    Tenant,
    UserAccount,
    UserRoleAssignment,
)
from forgesight.oidc import JWKSCache, resolve_or_provision_oidc_user, verify_oidc_jwt
from forgesight.rbac import BOOTSTRAP_ROLES, ROLE_PERMISSIONS, ensure_tenant_and_rbac
from forgesight.routers.deps import (
    PrincipalDep,
    SessionDep,
    TenantsManageDep,
    UsersManageDep,
)
from forgesight.schemas import (
    LoginRequest,
    RoleRead,
    TenantCreate,
    TenantRead,
    UserCreate,
    UserRead,
    UserStatusUpdate,
)
from forgesight.security import (
    COOKIE_NAME,
    CSRF_COOKIE_NAME,
    LoginRateLimiter,
    hash_password,
    issue_session,
    verify_password,
    verify_secret,
)

router = APIRouter()
logger = logging.getLogger(__name__)


def _user_read(user: UserAccount) -> UserRead:
    roles = sorted({assignment.role.name for assignment in user.role_assignments})
    return UserRead(
        id=user.id,
        tenant_id=user.tenant_id,
        username=user.username,
        email=user.email,
        display_name=user.display_name,
        status=user.status,
        roles=roles,
        created_at=user.created_at,
    )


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
    if settings.auth_mode == "keycloak":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local credential login is disabled; sign in with Keycloak",
        )
    rate_limiter: LoginRateLimiter = request.app.state.rate_limiter
    client_host = request.client.host if request.client else "unknown"
    rate_key = f"{client_host}:{payload.username or 'api-key'}"
    rate_limiter.check(
        rate_key,
        max_attempts=settings.auth_rate_limit_max_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )

    actor = "local-operator"
    user_id: str | None = None
    roles: tuple[str, ...] = BOOTSTRAP_ROLES

    if payload.api_key is not None:
        if not verify_secret(payload.api_key, settings):
            rate_limiter.record_failure(
                rate_key, window_seconds=settings.auth_rate_limit_window_seconds
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials"
            )
    else:
        assert payload.username is not None and payload.password is not None
        try:
            with request.app.state.session_factory() as lookup_session:
                user = lookup_session.scalar(
                    select(UserAccount)
                    .options(
                        joinedload(UserAccount.role_assignments).joinedload(
                            UserRoleAssignment.role
                        )
                    )
                    .where(
                        UserAccount.tenant_id == settings.tenant_id,
                        UserAccount.username == payload.username,
                    )
                )
        except SQLAlchemyError as exc:
            logger.exception("Could not look up user credentials")
            raise HTTPException(
                status_code=503, detail="Authentication service is temporarily unavailable"
            ) from exc
        if (
            user is None
            or user.status != "active"
            or not verify_password(payload.password, user.password_hash)
        ):
            rate_limiter.record_failure(
                rate_key, window_seconds=settings.auth_rate_limit_window_seconds
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials"
            )
        actor = user.username
        user_id = user.id
        roles = tuple(sorted({assignment.role.name for assignment in user.role_assignments}))

    try:
        with request.app.state.session_factory.begin() as session:
            ensure_tenant_and_rbac(session, settings.tenant_id)
            session.execute(
                delete(RevokedSession).where(RevokedSession.expires_at <= datetime.now(UTC))
            )
            session.add(
                AuditEvent(
                    tenant_id=settings.tenant_id,
                    actor=actor,
                    action="auth.login",
                    target_id=user_id or "local-session",
                )
            )
    except SQLAlchemyError as exc:
        logger.exception("Could not persist login audit or prune expired session markers")
        raise HTTPException(
            status_code=503, detail="Authentication service is temporarily unavailable"
        ) from exc
    rate_limiter.reset(rate_key)
    session_token, csrf_token = issue_session(
        settings, subject=actor, user_id=user_id, roles=roles
    )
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


@router.get("/auth/oidc/config")
def oidc_config(request: Request) -> dict[str, object]:
    settings: Settings = request.app.state.settings
    issuer = settings.keycloak_issuer_url.strip().rstrip("/")
    oidc_enabled = settings.auth_mode in {"hybrid", "keycloak"} and bool(issuer)
    return {
        "auth_mode": settings.auth_mode,
        "oidc_enabled": oidc_enabled,
        "issuer_url": issuer or None,
        "client_id": settings.keycloak_client_id if oidc_enabled else None,
    }


@router.post("/auth/oidc/session")
def oidc_exchange_session(
    request: Request, response: Response, session: SessionDep
) -> dict[str, object]:
    settings: Settings = request.app.state.settings
    if settings.auth_mode == "local":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Keycloak OIDC authentication is disabled in local auth mode",
        )
    auth_header = request.headers.get("authorization", "")
    if not auth_header.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token required in Authorization header",
        )
    bearer_token = auth_header[7:].strip()
    if not bearer_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token is empty",
        )
    rate_limiter: LoginRateLimiter = request.app.state.rate_limiter
    client_host = request.client.host if request.client else "unknown"
    rate_key = f"{client_host}:oidc"
    rate_limiter.check(
        rate_key,
        max_attempts=settings.auth_rate_limit_max_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
    jwks_cache: JWKSCache = request.app.state.jwks_cache
    try:
        claims = verify_oidc_jwt(bearer_token, settings, jwks_cache)
        user, db_roles, _permissions, resolved_tenant_id = resolve_or_provision_oidc_user(
            session,
            claims=claims,
            configured_tenant_id=settings.tenant_id,
        )
    except HTTPException as exc:
        if exc.status_code in {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN}:
            rate_limiter.record_failure(
                rate_key, window_seconds=settings.auth_rate_limit_window_seconds
            )
            detail_text = str(exc.detail)
            if "tenant" not in detail_text.lower():
                try:
                    with request.app.state.session_factory.begin() as audit_session:
                        ensure_tenant_and_rbac(audit_session, settings.tenant_id)
                        audit_session.add(
                            AuditEvent(
                                tenant_id=settings.tenant_id,
                                actor=f"oidc:{client_host}",
                                action="auth.oidc.failed",
                                target_id=detail_text[:100],
                            )
                        )
                except SQLAlchemyError:
                    logger.warning("Could not persist OIDC failure audit event")
        raise

    try:
        session.execute(
            delete(RevokedSession).where(RevokedSession.expires_at <= datetime.now(UTC))
        )
        session.add(
            AuditEvent(
                tenant_id=resolved_tenant_id,
                actor=user.username,
                action="auth.oidc.login",
                target_id=user.id,
            )
        )
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        logger.exception("Could not persist OIDC login audit")
        raise HTTPException(
            status_code=503, detail="Authentication service is temporarily unavailable"
        ) from exc

    rate_limiter.reset(rate_key)
    session_token, csrf_token = issue_session(
        settings,
        subject=user.username,
        user_id=user.id,
        tenant_id=resolved_tenant_id,
        roles=db_roles,
    )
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
    return {
        "status": "authenticated",
        "actor": user.username,
        "tenant_id": resolved_tenant_id,
        "roles": list(db_roles),
    }


@router.post("/auth/logout")
def logout(
    request: Request, response: Response, session: SessionDep, principal: PrincipalDep
) -> dict[str, str]:
    session.add(
        RevokedSession(
            session_id=request.state.session_id,
            tenant_id=principal.tenant_id,
            expires_at=request.state.session_expires_at,
        )
    )
    session.add(
        AuditEvent(
            tenant_id=principal.tenant_id,
            actor=principal.actor,
            action="auth.logout",
            target_id=principal.user_id or "local-session",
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
            or existing_revocation.tenant_id != principal.tenant_id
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
def session_status(principal: PrincipalDep) -> dict[str, object]:
    return {
        "status": "authenticated",
        "actor": principal.actor,
        "tenant_id": principal.tenant_id,
        "roles": list(principal.roles),
        "permissions": sorted(principal.permissions),
    }


@router.get("/roles", response_model=list[RoleRead])
def list_roles(session: SessionDep, principal: UsersManageDep) -> list[Role]:
    ensure_tenant_and_rbac(session, principal.tenant_id)
    session.commit()
    return list(session.scalars(select(Role).order_by(Role.name.asc())))


@router.get("/users", response_model=list[UserRead])
def list_users(
    session: SessionDep, principal: UsersManageDep
) -> list[UserRead]:
    tenant_id = principal.tenant_id
    users = (
        session.scalars(
            select(UserAccount)
            .options(joinedload(UserAccount.role_assignments).joinedload(UserRoleAssignment.role))
            .where(UserAccount.tenant_id == tenant_id)
            .order_by(UserAccount.username.asc())
        )
        .unique()
        .all()
    )
    return [_user_read(user) for user in users]


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    session: SessionDep,
    principal: UsersManageDep,
) -> UserRead:
    tenant_id = principal.tenant_id
    requested_roles = sorted(set(payload.roles))
    unknown_roles = [name for name in requested_roles if name not in ROLE_PERMISSIONS]
    if unknown_roles:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unknown role(s): {', '.join(unknown_roles)}",
        )
    if (
        "platform_super_admin" in requested_roles
        and "platform_super_admin" not in principal.roles
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only platform_super_admin may assign platform_super_admin role",
        )

    ensure_tenant_and_rbac(session, tenant_id)
    session.flush()
    role_rows = {
        role.name: role
        for role in session.scalars(select(Role).where(Role.name.in_(requested_roles))).all()
    }
    user = UserAccount(
        tenant_id=tenant_id,
        username=payload.username,
        email=payload.email,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        status="active",
    )
    session.add(user)
    try:
        session.flush()
        for role_name in requested_roles:
            session.add(
                UserRoleAssignment(
                    tenant_id=tenant_id,
                    user_id=user.id,
                    role_id=role_rows[role_name].id,
                    assigned_by=principal.actor,
                )
            )
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=principal.actor,
                action="user.created",
                target_id=user.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this username or email already exists in the tenant",
        ) from exc

    stored = session.scalar(
        select(UserAccount)
        .options(joinedload(UserAccount.role_assignments).joinedload(UserRoleAssignment.role))
        .where(UserAccount.id == user.id)
    )
    assert stored is not None
    return _user_read(stored)


@router.post("/users/{user_id}/status", response_model=UserRead)
def update_user_status(
    user_id: str,
    payload: UserStatusUpdate,
    session: SessionDep,
    principal: UsersManageDep,
) -> UserRead:
    tenant_id = principal.tenant_id
    user = session.scalar(
        select(UserAccount)
        .options(joinedload(UserAccount.role_assignments).joinedload(UserRoleAssignment.role))
        .where(UserAccount.id == user_id, UserAccount.tenant_id == tenant_id)
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    target_roles = {assignment.role.name for assignment in user.role_assignments}
    if (
        "platform_super_admin" in target_roles
        and "platform_super_admin" not in principal.roles
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only platform_super_admin may update platform_super_admin status",
        )
    user.status = payload.status
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=principal.actor,
            action=f"user.status.{payload.status}",
            target_id=user.id,
        )
    )
    session.commit()
    session.refresh(user)
    return _user_read(user)


@router.get("/tenants", response_model=list[TenantRead])
def list_tenants(session: SessionDep, _principal: TenantsManageDep) -> list[Tenant]:
    return list(session.scalars(select(Tenant).order_by(Tenant.created_at.asc())))


@router.post("/tenants", response_model=TenantRead, status_code=status.HTTP_201_CREATED)
def create_tenant(
    payload: TenantCreate,
    session: SessionDep,
    principal: TenantsManageDep,
) -> Tenant:
    tenant = Tenant(id=payload.id, name=payload.name, status="active")
    session.add(tenant)
    try:
        session.flush()
        session.add(
            AuditEvent(
                tenant_id=principal.tenant_id,
                actor=principal.actor,
                action="tenant.created",
                target_id=tenant.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A tenant with this ID or name already exists",
        ) from exc
    session.refresh(tenant)
    return tenant
