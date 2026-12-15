"""Health, session authentication, RBAC user administration, and tenant endpoints."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import Exists, and_, delete, exists, func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from forgesight.config import Settings
from forgesight.models import (
    AIModel,
    Asset,
    AuditEvent,
    Dataset,
    Inspection,
    OtpChallenge,
    OtpLockout,
    QualityMemoryEntry,
    Review,
    RevokedSession,
    Role,
    Tenant,
    UserAccount,
    UserRoleAssignment,
    WorkflowExecution,
)
from forgesight.oidc import (
    JWKSCache,
    resolve_effective_tenant,
    resolve_or_provision_oidc_user,
    verify_oidc_jwt,
)
from forgesight.otp import (
    ensure_account_not_otp_locked,
    get_or_create_otp_config,
    issue_email_otp_challenge,
    issue_passwordless_otp_for_account,
    mask_email,
    resend_email_otp_challenge,
    verify_credentials_with_keycloak,
    verify_email_otp_challenge,
)
from forgesight.rbac import (
    BOOTSTRAP_ROLES,
    ROLE_PERMISSIONS,
    ensure_tenant_and_rbac,
    normalize_role_name,
)
from forgesight.routers.admin_users import (
    fetch_user_with_roles,
    parse_zone_ids,
    serialize_user_read,
)
from forgesight.routers.deps import (
    PrincipalDep,
    SessionDep,
    SuperAdminDep,
    TenantsManageDep,
    UsersManageDep,
)
from forgesight.schemas import (
    EmailOtpLoginStartRequest,
    EmailOtpLoginStartResponse,
    EmailOtpResendRequest,
    EmailOtpVerifyRequest,
    LoginRequest,
    OtpConfigRead,
    OtpConfigUpdate,
    OtpLockoutRead,
    OtpPolicyBundleRead,
    PasswordlessOtpRequest,
    PasswordlessOtpResendRequest,
    PasswordlessOtpVerifyRequest,
    PasswordlessOtpVerifyResponse,
    PlatformActivityRead,
    PlatformOverviewRead,
    RegisterRequest,
    RoleRead,
    RoleSummaryRead,
    TenantCreate,
    TenantDrilldownRead,
    TenantDrilldownUserRead,
    TenantRead,
    TenantSummaryRead,
    UserCreate,
    UserProfileUpdateRequest,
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
from forgesight.services.audit_chain import record_chained_audit

router = APIRouter()
logger = logging.getLogger(__name__)


def _set_session_cookies(
    response: Response, settings: Settings, session_token: str, csrf_token: str
) -> None:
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
    if settings.auth_mode != "local":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Keycloak email and OTP authentication is required",
        )
    rate_limiter: LoginRateLimiter = request.app.state.rate_limiter
    client_host = request.client.host if request.client else "unknown"
    rate_key = f"{client_host}:{payload.username or 'api-key'}"
    rate_limiter.check(
        rate_key,
        max_attempts=settings.auth_rate_limit_max_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )

    actor = "dev-service-account"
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
        if payload.username is None or payload.password is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Username and password are required",
            )
        try:
            with request.app.state.session_factory() as lookup_session:
                user = (
                    lookup_session.scalars(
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
                    .unique()
                    .first()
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
    _set_session_cookies(response, settings, session_token, csrf_token)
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
            # pyrefly: ignore[unnecessary-type-conversion]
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
        plant_id=user.plant_id,
        zone_ids=tuple(parse_zone_ids(user.zone_ids_json)),
    )
    _set_session_cookies(response, settings, session_token, csrf_token)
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


@router.post("/auth/login/start", response_model=EmailOtpLoginStartResponse)
def login_email_otp_start(
    payload: EmailOtpLoginStartRequest, request: Request, session: SessionDep
) -> EmailOtpLoginStartResponse:
    settings: Settings = request.app.state.settings
    if settings.auth_mode not in {"hybrid", "keycloak"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Keycloak Email OTP authentication is disabled in local auth mode",
        )

    normalized_email = payload.email.strip().lower()
    rate_limiter: LoginRateLimiter = request.app.state.rate_limiter
    client_host = request.client.host if request.client else "unknown"
    rate_key = f"{client_host}:{normalized_email}"
    rate_limiter.check(
        rate_key,
        max_attempts=settings.auth_rate_limit_max_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )

    config = get_or_create_otp_config(session)
    ensure_account_not_otp_locked(
        session,
        email=normalized_email,
        config=config,
        now=datetime.now(UTC),
    )

    try:
        kc_result = verify_credentials_with_keycloak(
            normalized_email,
            payload.password,
            settings,
            verifier_override=getattr(request.app.state, "keycloak_verifier", None),
        )
    except HTTPException as exc:
        if exc.status_code in {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN}:
            rate_limiter.record_failure(
                rate_key, window_seconds=settings.auth_rate_limit_window_seconds
            )
            try:
                ensure_tenant_and_rbac(session, settings.tenant_id)
                session.add(
                    AuditEvent(
                        tenant_id=settings.tenant_id,
                        actor=normalized_email[:200],
                        action="auth.login.failed",
                        # pyrefly: ignore[unnecessary-type-conversion]
                        target_id=str(exc.detail)[:100],
                    )
                )
                session.commit()
            except SQLAlchemyError:
                session.rollback()
        raise

    claims = kc_result.claims
    effective_tenant_id = resolve_effective_tenant(
        session, claims=claims, configured_tenant_id=settings.tenant_id
    )
    if payload.scope == "admin" and "platform_super_admin" not in claims.roles:
        session.add(
            AuditEvent(
                tenant_id=effective_tenant_id,
                actor=claims.email,
                action="auth.admin.denied",
                target_id="/admin",
            )
        )
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin role is required to sign in at /admin",
        )

    challenge, active_config = issue_email_otp_challenge(
        session,
        claims=claims,
        effective_tenant_id=effective_tenant_id,
        login_scope=payload.scope,
        settings=settings,
        sender_override=getattr(request.app.state, "otp_sender", None),
    )
    session.add(
        AuditEvent(
            tenant_id=effective_tenant_id,
            actor=claims.email,
            action="auth.otp.sent",
            target_id=challenge.id,
        )
    )
    session.commit()
    return EmailOtpLoginStartResponse(
        status="otp_required",
        challenge_id=challenge.id,
        masked_email=mask_email(claims.email),
        expires_in_seconds=active_config.otp_expiry_seconds,
        resend_cooldown_seconds=active_config.resend_cooldown_seconds,
        max_attempts=active_config.max_verification_attempts,
    )


@router.post("/auth/login/resend-otp", response_model=EmailOtpLoginStartResponse)
def login_email_otp_resend(
    payload: EmailOtpResendRequest, request: Request, session: SessionDep
) -> EmailOtpLoginStartResponse:
    settings: Settings = request.app.state.settings
    if settings.auth_mode not in {"hybrid", "keycloak"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Keycloak Email OTP authentication is disabled in local auth mode",
        )
    challenge, active_config = resend_email_otp_challenge(
        session,
        challenge_id=payload.challenge_id,
        login_scope=payload.scope,
        settings=settings,
        sender_override=getattr(request.app.state, "otp_sender", None),
    )
    session.add(
        AuditEvent(
            tenant_id=challenge.tenant_id,
            actor=challenge.email,
            action="auth.otp.resent",
            target_id=challenge.id,
        )
    )
    session.commit()
    return EmailOtpLoginStartResponse(
        status="otp_required",
        challenge_id=challenge.id,
        masked_email=mask_email(challenge.email),
        expires_in_seconds=active_config.otp_expiry_seconds,
        resend_cooldown_seconds=active_config.resend_cooldown_seconds,
        max_attempts=active_config.max_verification_attempts,
    )


@router.post("/auth/login/verify-otp")
def login_email_otp_verify(
    payload: EmailOtpVerifyRequest,
    request: Request,
    response: Response,
    session: SessionDep,
) -> dict[str, object]:
    settings: Settings = request.app.state.settings
    if settings.auth_mode not in {"hybrid", "keycloak"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Keycloak Email OTP authentication is disabled in local auth mode",
        )
    claims = verify_email_otp_challenge(
        session,
        challenge_id=payload.challenge_id,
        otp_code=payload.otp_code,
        login_scope=payload.scope,
        settings=settings,
    )
    if payload.scope == "admin" and "platform_super_admin" not in claims.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin role is required to sign in at /admin",
        )

    user, db_roles, _permissions, resolved_tenant_id = resolve_or_provision_oidc_user(
        session,
        claims=claims,
        configured_tenant_id=settings.tenant_id,
    )
    if payload.scope == "admin" and "platform_super_admin" not in db_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin role is required to sign in at /admin",
        )

    session.execute(
        delete(RevokedSession).where(RevokedSession.expires_at <= datetime.now(UTC))
    )
    session.add(
        AuditEvent(
            tenant_id=resolved_tenant_id,
            actor=user.username,
            action="auth.otp.verified",
            target_id=user.id,
        )
    )
    session.commit()

    rate_limiter: LoginRateLimiter = request.app.state.rate_limiter
    client_host = request.client.host if request.client else "unknown"
    rate_limiter.reset(f"{client_host}:{claims.email}")

    session_token, csrf_token = issue_session(
        settings,
        subject=user.username,
        user_id=user.id,
        tenant_id=resolved_tenant_id,
        roles=db_roles,
        plant_id=user.plant_id,
        zone_ids=tuple(parse_zone_ids(user.zone_ids_json)),
    )
    _set_session_cookies(response, settings, session_token, csrf_token)
    return {
        "status": "authenticated",
        "actor": user.username,
        "tenant_id": resolved_tenant_id,
        "roles": list(db_roles),
    }


def _build_otp_policy_bundle(session: Session) -> OtpPolicyBundleRead:
    cfg = get_or_create_otp_config(session)
    now = datetime.now(UTC)
    lockouts = list(
        session.scalars(
            select(OtpLockout)
            .where(OtpLockout.locked_until.is_not(None))
            .order_by(OtpLockout.updated_at.desc())
        ).all()
    )
    active = [
        row
        for row in lockouts
        if row.locked_until is not None
        and (
            not cfg.auto_unlock_enabled
            or (
                row.locked_until.replace(tzinfo=UTC)
                if row.locked_until.tzinfo is None
                else row.locked_until
            )
            > now
        )
    ]
    return OtpPolicyBundleRead(
        config=OtpConfigRead.model_validate(cfg),
        active_lockouts=[OtpLockoutRead.model_validate(row) for row in active],
    )


@router.get("/auth/otp-config", response_model=OtpPolicyBundleRead)
def get_otp_config(session: SessionDep, _principal: SuperAdminDep) -> OtpPolicyBundleRead:
    bundle = _build_otp_policy_bundle(session)
    session.commit()
    return bundle


@router.put("/auth/otp-config", response_model=OtpPolicyBundleRead)
def update_otp_config(
    payload: OtpConfigUpdate, session: SessionDep, principal: SuperAdminDep
) -> OtpPolicyBundleRead:
    cfg = get_or_create_otp_config(session)
    cfg.otp_expiry_seconds = payload.otp_expiry_seconds
    cfg.resend_cooldown_seconds = payload.resend_cooldown_seconds
    cfg.max_verification_attempts = payload.max_verification_attempts
    cfg.lockout_duration_seconds = payload.lockout_duration_seconds
    cfg.auto_unlock_enabled = payload.auto_unlock_enabled
    cfg.updated_by = principal.actor
    cfg.updated_at = datetime.now(UTC)
    session.add(
        AuditEvent(
            tenant_id=principal.tenant_id,
            actor=principal.actor,
            action="auth.otp_config.updated",
            target_id="default",
        )
    )
    session.commit()
    return _build_otp_policy_bundle(session)


@router.post("/auth/otp-lockouts/{email}/unlock", response_model=OtpLockoutRead)
def unlock_otp_lockout(
    email: str, session: SessionDep, principal: SuperAdminDep
) -> OtpLockoutRead:
    normalized = email.strip().lower()
    lockout = session.get(OtpLockout, normalized)
    if lockout is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No lockout record found for that account",
        )
    now = datetime.now(UTC)
    lockout.locked_until = None
    lockout.failed_attempts_total = 0
    lockout.unlocked_by = principal.actor
    lockout.unlocked_at = now
    session.add(
        AuditEvent(
            tenant_id=principal.tenant_id,
            actor=principal.actor,
            action="auth.otp.unlocked_by_admin",
            target_id=normalized[:100],
        )
    )
    session.commit()
    session.refresh(lockout)
    return OtpLockoutRead.model_validate(lockout)


_ROLE_HOME_PRIORITY: tuple[tuple[str, str], ...] = (
    ("platform_super_admin", "/super-admin/control-plane"),
    ("plant_admin", "/admin/plant"),
    ("quality_engineer", "/quality/workbench"),
    ("machine_operator", "/operator/hmi"),
    ("maintenance_engineer", "/maintenance/reliability"),
    ("ml_engineer", "/ml/studio"),
    ("compliance_auditor", "/audit/ledger"),
)


def _role_home_route(roles: tuple[str, ...] | list[str]) -> str:
    normalized = {normalize_role_name(r) for r in roles}
    for role_key, route in _ROLE_HOME_PRIORITY:
        if role_key in normalized:
            return route
    return "/overview"


@router.post("/auth/otp/request", response_model=EmailOtpLoginStartResponse)
@router.post("/auth/login-otp/request", response_model=EmailOtpLoginStartResponse)
def request_passwordless_email_otp(
    payload: PasswordlessOtpRequest, request: Request, session: SessionDep
) -> EmailOtpLoginStartResponse:
    settings: Settings = request.app.state.settings
    normalized_email = payload.email.strip().lower()
    rate_limiter: LoginRateLimiter = request.app.state.rate_limiter
    client_host = request.client.host if request.client else "unknown"
    rate_key = f"{client_host}:otp:{normalized_email}"
    rate_limiter.check(
        rate_key,
        max_attempts=settings.auth_rate_limit_max_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )

    user = (
        session.scalars(
            select(UserAccount)
            .options(joinedload(UserAccount.role_assignments).joinedload(UserRoleAssignment.role))
            .where(func.lower(UserAccount.email) == normalized_email)
            .order_by(UserAccount.created_at.asc())
        )
        .unique()
        .first()
    )
    if (
        user is None
        or user.status != "active"
        or not verify_password(payload.password, user.password_hash)
    ):
        rate_limiter.record_failure(
            rate_key, window_seconds=settings.auth_rate_limit_window_seconds
        )
        session.add(
            AuditEvent(
                tenant_id=user.tenant_id if user is not None else settings.tenant_id,
                actor=normalized_email[:200],
                action="auth.otp.credential_failed",
                target_id="invalid_email_or_password",
            )
        )
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    roles = tuple(
        sorted({normalize_role_name(a.role.name) for a in user.role_assignments})
    ) or ("machine_operator",)
    challenge, active_config = issue_passwordless_otp_for_account(
        session,
        keycloak_sub=user.keycloak_user_id or f"local-user:{user.id}",
        email=user.email,
        username=user.username,
        display_name=user.display_name,
        tenant_id=user.tenant_id,
        roles=roles,
        settings=settings,
        sender_override=getattr(request.app.state, "otp_sender", None),
        request_ip=client_host,
    )
    session.add(
        AuditEvent(
            tenant_id=user.tenant_id,
            actor=user.email,
            action="auth.otp.requested",
            target_id=challenge.id,
        )
    )
    session.commit()
    return EmailOtpLoginStartResponse(
        status="otp_required",
        challenge_id=challenge.id,
        masked_email=mask_email(user.email),
        expires_in_seconds=active_config.otp_expiry_seconds,
        resend_cooldown_seconds=active_config.resend_cooldown_seconds,
        max_attempts=active_config.max_verification_attempts,
    )


def _resolve_active_otp_challenge_id(
    session: Session, *, challenge_id: str | None, email: str | None
) -> str:
    if challenge_id:
        return challenge_id
    if email:
        normalized = email.strip().lower()
        latest = session.scalar(
            select(OtpChallenge)
            .where(
                func.lower(OtpChallenge.email) == normalized,
                OtpChallenge.login_scope == "unified",
                OtpChallenge.consumed_at.is_(None),
                OtpChallenge.invalidated_at.is_(None),
            )
            .order_by(OtpChallenge.created_at.desc())
        )
        if latest is not None:
            return latest.id
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No active verification challenge found; verify credentials and request a new OTP",
    )


@router.post("/auth/otp/resend", response_model=EmailOtpLoginStartResponse)
@router.post("/auth/login-otp/resend", response_model=EmailOtpLoginStartResponse)
def resend_passwordless_email_otp(
    payload: PasswordlessOtpResendRequest, request: Request, session: SessionDep
) -> EmailOtpLoginStartResponse:
    settings: Settings = request.app.state.settings
    client_host = request.client.host if request.client else "unknown"
    resolved_challenge_id = _resolve_active_otp_challenge_id(
        session, challenge_id=payload.challenge_id, email=payload.email
    )
    challenge, active_config = resend_email_otp_challenge(
        session,
        challenge_id=resolved_challenge_id,
        login_scope="unified",
        settings=settings,
        sender_override=getattr(request.app.state, "otp_sender", None),
        request_ip=client_host,
        allow_dev_console_fallback=(settings.app_env != "production"),
    )
    session.add(
        AuditEvent(
            tenant_id=challenge.tenant_id,
            actor=challenge.email,
            action="auth.otp.resent",
            target_id=challenge.id,
        )
    )
    session.commit()
    return EmailOtpLoginStartResponse(
        status="otp_required",
        challenge_id=challenge.id,
        masked_email=mask_email(challenge.email),
        expires_in_seconds=active_config.otp_expiry_seconds,
        resend_cooldown_seconds=active_config.resend_cooldown_seconds,
        max_attempts=active_config.max_verification_attempts,
    )


@router.post("/auth/otp/verify", response_model=PasswordlessOtpVerifyResponse)
@router.post("/auth/login-otp/verify", response_model=PasswordlessOtpVerifyResponse)
def verify_passwordless_email_otp(
    payload: PasswordlessOtpVerifyRequest,
    request: Request,
    response: Response,
    session: SessionDep,
) -> PasswordlessOtpVerifyResponse:
    settings: Settings = request.app.state.settings
    resolved_challenge_id = _resolve_active_otp_challenge_id(
        session, challenge_id=payload.challenge_id, email=payload.email
    )
    claims = verify_email_otp_challenge(
        session,
        challenge_id=resolved_challenge_id,
        otp_code=payload.otp_code,
        login_scope="unified",
        settings=settings,
    )
    user = (
        session.scalars(
            select(UserAccount)
            .options(joinedload(UserAccount.role_assignments).joinedload(UserRoleAssignment.role))
            .where(
                UserAccount.tenant_id == (claims.tenant_id or settings.tenant_id),
                func.lower(UserAccount.email) == claims.email.strip().lower(),
            )
        )
        .unique()
        .first()
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is no longer provisioned",
        )
    if user.status != "active":
        raise HTTPException(status_code=423, detail="Account is disabled or locked")

    user.email_verified = True
    db_roles = sorted(
        {normalize_role_name(assignment.role.name) for assignment in user.role_assignments}
    )
    if not db_roles:
        db_roles = [normalize_role_name(r) for r in claims.roles] or ["machine_operator"]

    session.execute(
        delete(RevokedSession).where(RevokedSession.expires_at <= datetime.now(UTC))
    )
    record_chained_audit(
        session,
        tenant_id=user.tenant_id,
        actor=user.username,
        action="auth.otp.verified",
        target_id=user.id,
    )
    session.commit()

    rate_limiter: LoginRateLimiter = request.app.state.rate_limiter
    client_host = request.client.host if request.client else "unknown"
    rate_limiter.reset(f"{client_host}:otp:{claims.email}")

    zone_tuple = tuple(parse_zone_ids(user.zone_ids_json))
    session_token, csrf_token = issue_session(
        settings,
        subject=user.username,
        user_id=user.id,
        tenant_id=user.tenant_id,
        roles=tuple(db_roles),
        plant_id=user.plant_id,
        zone_ids=zone_tuple,
    )
    _set_session_cookies(response, settings, session_token, csrf_token)
    role_home = _role_home_route(db_roles)
    return PasswordlessOtpVerifyResponse(
        status="authenticated",
        actor=user.username,
        email=user.email,
        tenant_id=user.tenant_id,
        roles=db_roles,
        profile_completed=user.profile_completed,
        redirect_to=role_home if user.profile_completed else "/welcome",
    )


@router.post("/auth/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: RegisterRequest,
    request: Request,
    session: SessionDep,
) -> UserRead:
    """Self-service registration endpoint restricted to local dev legacy mode."""
    settings: Settings = request.app.state.settings
    if settings.auth_mode in {"hybrid", "keycloak"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public self-registration is disabled. Contact your Platform Super Admin.",
        )
    tenant_id = settings.tenant_id
    ensure_tenant_and_rbac(session, tenant_id)
    session.flush()
    canonical_role = normalize_role_name(payload.requested_role)
    role_row = session.scalar(select(Role).where(Role.name == canonical_role))
    if role_row is None:
        raise HTTPException(status_code=422, detail="Requested role is invalid")
    user = UserAccount(
        tenant_id=tenant_id,
        username=payload.employee_id.strip().lower(),
        email=payload.email.strip().lower(),
        display_name=payload.full_name.strip(),
        email_verified=True,
        password_hash=hash_password(payload.password),
        status="active",
    )
    session.add(user)
    try:
        session.flush()
        session.add(
            UserRoleAssignment(
                tenant_id=tenant_id,
                user_id=user.id,
                role_id=role_row.id,
                assigned_by=f"self_register:{payload.shift}",
            )
        )
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor=user.username,
                action="auth.registered",
                target_id=user.id,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this Employee ID or work email already exists",
        ) from exc

    stored = fetch_user_with_roles(session, user.id)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registered user could not be loaded",
        )
    return serialize_user_read(stored)


@router.get("/auth/session")
def session_status(session: SessionDep, principal: PrincipalDep) -> dict[str, object]:
    user = None
    if principal.user_id:
        user = session.get(UserAccount, principal.user_id)
    if user is None:
        user = session.scalar(
            select(UserAccount).where(
                UserAccount.tenant_id == principal.tenant_id,
                UserAccount.username == principal.actor,
            )
        )
    zone_ids = list(principal.zone_ids)
    plant_id = principal.plant_id
    email = principal.actor if "@" in principal.actor else f"{principal.actor}@forgesight.local"
    full_name = principal.actor
    profile_completed = False
    employee_id: str | None = None
    phone_number: str | None = None
    department: str | None = None
    designation: str | None = None
    shift: str | None = None
    if user is not None:
        email = user.email
        full_name = user.display_name
        profile_completed = user.profile_completed
        employee_id = user.employee_id
        phone_number = user.phone_number
        department = user.department
        designation = user.designation
        shift = user.shift
        plant_id = user.plant_id or plant_id
        if not zone_ids:
            zone_ids = parse_zone_ids(user.zone_ids_json)
    return {
        "status": "authenticated",
        "actor": principal.actor,
        "email": email,
        "full_name": full_name,
        "employee_id": employee_id,
        "phone_number": phone_number,
        "department": department,
        "designation": designation,
        "shift": shift,
        "profile_completed": profile_completed,
        "tenant_id": principal.tenant_id,
        "plant_id": plant_id,
        "zone_ids": zone_ids,
        "roles": list(principal.roles),
        "permissions": sorted(principal.permissions),
    }


@router.patch("/users/me/profile")
def update_my_profile(
    payload: UserProfileUpdateRequest,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, object]:
    user = None
    if principal.user_id:
        user = session.get(UserAccount, principal.user_id)
    if user is None:
        user = session.scalar(
            select(UserAccount).where(
                UserAccount.tenant_id == principal.tenant_id,
                UserAccount.username == principal.actor,
            )
        )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Provisioned user profile could not be resolved",
        )
    user.display_name = payload.full_name.strip()
    user.employee_id = payload.employee_id.strip()
    user.phone_number = payload.phone_number.strip() or None
    user.department = payload.department.strip() or None
    user.designation = payload.designation.strip() or None
    user.plant_id = payload.plant_id.strip() or "PLANT-01"
    user.shift = payload.shift
    user.profile_completed = True
    record_chained_audit(
        session,
        tenant_id=user.tenant_id,
        actor=principal.actor,
        action="user.profile.completed",
        target_id=user.id,
    )
    session.commit()
    return {
        "status": "updated",
        "profile_completed": True,
        "redirect_to": _role_home_route(principal.roles),
        "employee_id": user.employee_id,
        "full_name": user.display_name,
        "plant_id": user.plant_id,
        "shift": user.shift,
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
    return [serialize_user_read(user) for user in users]


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    session: SessionDep,
    principal: UsersManageDep,
) -> UserRead:
    tenant_id = principal.tenant_id
    requested_roles = sorted({normalize_role_name(name) for name in payload.roles})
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

    stored = fetch_user_with_roles(session, user.id)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Created user could not be loaded",
        )
    return serialize_user_read(stored)


@router.post("/users/{user_id}/status", response_model=UserRead)
def update_user_status(
    user_id: str,
    payload: UserStatusUpdate,
    session: SessionDep,
    principal: UsersManageDep,
) -> UserRead:
    tenant_id = principal.tenant_id
    user = fetch_user_with_roles(session, user_id, tenant_id=tenant_id)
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
    refreshed = fetch_user_with_roles(session, user.id, tenant_id=tenant_id)
    if refreshed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return serialize_user_read(refreshed)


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


def _closing_review_subquery() -> Exists:
    return exists(
        select(Review.id).where(
            and_(
                Review.inspection_id == Inspection.id,
                Review.disposition.in_(("confirmed_defect", "false_positive")),
            )
        )
    )


def _compute_tenant_summary(session: Session, tenant: Tenant) -> TenantSummaryRead:
    tid = tenant.id
    # pyrefly: ignore[unnecessary-type-conversion]
    user_count = int(
        session.scalar(
            select(func.count()).select_from(UserAccount).where(UserAccount.tenant_id == tid)
        )
        or 0
    )
    # pyrefly: ignore[unnecessary-type-conversion]
    active_user_count = int(
        session.scalar(
            select(func.count())
            .select_from(UserAccount)
            .where(UserAccount.tenant_id == tid, UserAccount.status == "active")
        )
        or 0
    )
    # pyrefly: ignore[unnecessary-type-conversion]
    asset_count = int(
        session.scalar(select(func.count()).select_from(Asset).where(Asset.tenant_id == tid)) or 0
    )
    # pyrefly: ignore[unnecessary-type-conversion]
    inspection_count = int(
        session.scalar(
            select(func.count()).select_from(Inspection).where(Inspection.tenant_id == tid)
        )
        or 0
    )
    # pyrefly: ignore[unnecessary-type-conversion]
    anomaly_count = int(
        session.scalar(
            select(func.count())
            .select_from(Inspection)
            .where(Inspection.tenant_id == tid, Inspection.status == "anomaly_review")
        )
        or 0
    )
    # pyrefly: ignore[unnecessary-type-conversion]
    unresolved = int(
        session.scalar(
            select(func.count())
            .select_from(Inspection)
            .where(
                Inspection.tenant_id == tid,
                Inspection.status != "normal_pattern_review",
                ~_closing_review_subquery(),
            )
        )
        or 0
    )
    # pyrefly: ignore[unnecessary-type-conversion]
    review_count = int(
        session.scalar(
            select(func.count())
            .select_from(Review)
            .join(Inspection, Inspection.id == Review.inspection_id)
            .where(Inspection.tenant_id == tid)
        )
        or 0
    )
    # pyrefly: ignore[unnecessary-type-conversion]
    open_workflows = int(
        session.scalar(
            select(func.count())
            .select_from(WorkflowExecution)
            .where(
                WorkflowExecution.tenant_id == tid,
                WorkflowExecution.status.notin_(("closed", "rejected")),
            )
        )
        or 0
    )
    # pyrefly: ignore[unnecessary-type-conversion]
    dataset_count = int(
        session.scalar(select(func.count()).select_from(Dataset).where(Dataset.tenant_id == tid))
        or 0
    )
    # pyrefly: ignore[unnecessary-type-conversion]
    model_count = int(
        session.scalar(select(func.count()).select_from(AIModel).where(AIModel.tenant_id == tid))
        or 0
    )
    # pyrefly: ignore[unnecessary-type-conversion]
    qm_count = int(
        session.scalar(
            select(func.count())
            .select_from(QualityMemoryEntry)
            .where(QualityMemoryEntry.tenant_id == tid)
        )
        or 0
    )
    anomaly_rate = round((anomaly_count / inspection_count) * 100.0, 1) if inspection_count else 0.0
    return TenantSummaryRead(
        tenant_id=tid,
        tenant_name=tenant.name,
        status=tenant.status,
        created_at=tenant.created_at,
        user_count=user_count,
        active_user_count=active_user_count,
        asset_count=asset_count,
        inspection_count=inspection_count,
        anomaly_count=anomaly_count,
        unresolved_inspections=unresolved,
        review_count=review_count,
        open_workflows=open_workflows,
        dataset_count=dataset_count,
        model_count=model_count,
        quality_memory_count=qm_count,
        anomaly_rate=anomaly_rate,
    )


@router.get("/admin/overview", response_model=PlatformOverviewRead)
def admin_global_overview(
    session: SessionDep, principal: SuperAdminDep
) -> PlatformOverviewRead:
    ensure_tenant_and_rbac(session, principal.tenant_id)
    tenants = list(session.scalars(select(Tenant).order_by(Tenant.created_at.asc())).all())
    tenant_summaries = [_compute_tenant_summary(session, tenant) for tenant in tenants]

    all_users = (
        session.scalars(
            select(UserAccount).options(
                joinedload(UserAccount.role_assignments).joinedload(UserRoleAssignment.role)
            )
        )
        .unique()
        .all()
    )
    roles = list(session.scalars(select(Role).order_by(Role.name.asc())).all())
    role_summaries: list[RoleSummaryRead] = []
    for role in roles:
        matched_users = [
            u for u in all_users if any(a.role.name == role.name for a in u.role_assignments)
        ]
        role_summaries.append(
            RoleSummaryRead(
                role_name=role.name,
                description=role.description,
                user_count=len(matched_users),
                active_user_count=sum(1 for u in matched_users if u.status == "active"),
                tenant_count=len({u.tenant_id for u in matched_users}),
            )
        )

    session.add(
        AuditEvent(
            tenant_id=principal.tenant_id,
            actor=principal.actor,
            action="admin.global_overview.viewed",
            target_id="platform",
        )
    )
    session.commit()

    recent_events = list(
        session.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(25)).all()
    )
    return PlatformOverviewRead(
        total_tenants=len(tenants),
        active_tenants=sum(1 for t in tenants if t.status == "active"),
        total_users=len(all_users),
        active_users=sum(1 for u in all_users if u.status == "active"),
        disabled_users=sum(1 for u in all_users if u.status != "active"),
        total_assets=sum(s.asset_count for s in tenant_summaries),
        total_inspections=sum(s.inspection_count for s in tenant_summaries),
        unresolved_inspections=sum(s.unresolved_inspections for s in tenant_summaries),
        total_reviews=sum(s.review_count for s in tenant_summaries),
        open_workflows=sum(s.open_workflows for s in tenant_summaries),
        total_datasets=sum(s.dataset_count for s in tenant_summaries),
        total_models=sum(s.model_count for s in tenant_summaries),
        total_quality_memory_entries=sum(s.quality_memory_count for s in tenant_summaries),
        role_summaries=role_summaries,
        tenant_summaries=tenant_summaries,
        recent_activity=[
            PlatformActivityRead(
                id=ev.id,
                tenant_id=ev.tenant_id,
                actor=ev.actor,
                action=ev.action,
                target_id=ev.target_id,
                created_at=ev.created_at,
            )
            for ev in recent_events
        ],
    )


@router.get("/admin/tenants/{tenant_id}/summary", response_model=TenantDrilldownRead)
def admin_tenant_drilldown(
    tenant_id: str, session: SessionDep, principal: SuperAdminDep
) -> TenantDrilldownRead:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    summary = _compute_tenant_summary(session, tenant)
    status_rows = session.execute(
        select(Inspection.status, func.count())
        .where(Inspection.tenant_id == tenant_id)
        .group_by(Inspection.status)
    ).all()
    # pyrefly: ignore[unnecessary-type-conversion]
    by_inspection_status = {str(st): int(cnt) for st, cnt in status_rows}

    review_rows = session.execute(
        select(Review.disposition, func.count())
        .join(Inspection, Inspection.id == Review.inspection_id)
        .where(Inspection.tenant_id == tenant_id)
        .group_by(Review.disposition)
    ).all()
    # pyrefly: ignore[unnecessary-type-conversion]
    reviews_by_disposition = {str(disp): int(cnt) for disp, cnt in review_rows}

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
    role_counts: dict[str, int] = {}
    drilldown_users: list[TenantDrilldownUserRead] = []
    for u in users:
        user_roles = sorted({a.role.name for a in u.role_assignments})
        for rname in user_roles:
            role_counts[rname] = role_counts.get(rname, 0) + 1
        drilldown_users.append(
            TenantDrilldownUserRead(
                id=u.id,
                username=u.username,
                email=u.email,
                display_name=u.display_name,
                status=u.status,
                roles=user_roles,
                created_at=u.created_at,
            )
        )

    session.add(
        AuditEvent(
            tenant_id=principal.tenant_id,
            actor=principal.actor,
            action="admin.tenant_summary.viewed",
            target_id=tenant_id[:100],
        )
    )
    session.commit()

    recent_events = list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.tenant_id == tenant_id)
            .order_by(AuditEvent.created_at.desc())
            .limit(20)
        ).all()
    )
    return TenantDrilldownRead(
        summary=summary,
        by_inspection_status=by_inspection_status,
        reviews_by_disposition=reviews_by_disposition,
        role_counts=role_counts,
        users=drilldown_users,
        recent_activity=[
            PlatformActivityRead(
                id=ev.id,
                tenant_id=ev.tenant_id,
                actor=ev.actor,
                action=ev.action,
                target_id=ev.target_id,
                created_at=ev.created_at,
            )
            for ev in recent_events
        ],
    )
