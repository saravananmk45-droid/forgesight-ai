"""Authentication, salted scrypt passwords, rate limiting, RBAC, and CSRF guards."""

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyCookie
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from forgesight.config import Settings
from forgesight.db import get_session
from forgesight.models import (
    AuditEvent,
    RevokedSession,
    Tenant,
    UserAccount,
    UserRoleAssignment,
)
from forgesight.oidc import JWKSCache, resolve_or_provision_oidc_user, verify_oidc_jwt
from forgesight.rbac import (
    BOOTSTRAP_ROLES,
    ensure_tenant_and_rbac,
    normalize_role_name,
    permissions_for_roles,
)

COOKIE_NAME = "forgesight_session"
CSRF_COOKIE_NAME = "forgesight_csrf"
CSRF_HEADER_NAME = "X-ForgeSight-CSRF"
SESSION_TTL_SECONDS = 8 * 60 * 60
SESSION_COOKIE_SECURITY = APIKeyCookie(
    name=COOKIE_NAME,
    scheme_name="ForgeSightSessionCookie",
    auto_error=False,
)
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AuthPrincipal:
    actor: str
    user_id: str | None
    tenant_id: str
    roles: tuple[str, ...]
    permissions: frozenset[str]
    plant_id: str | None = None
    zone_ids: tuple[str, ...] = ()

    @property
    def is_super_admin(self) -> bool:
        return "platform_super_admin" in self.roles

    @property
    def has_tenant_oversight(self) -> bool:
        """True for test/service sessions or roles explicitly granted tenant-wide oversight."""
        return self.user_id is None or bool(
            {
                "tenants:manage",
                "users:manage",
                "audit:read",
                "approvals:decide",
                "models:approve",
            }
            & self.permissions
        )


class LoginRateLimiter:
    """Thread-safe sliding-window rate limiter for local authentication attempts."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, *, max_attempts: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            entries = self._failures[key]
            while entries and entries[0] <= cutoff:
                entries.popleft()
            if len(entries) >= max_attempts:
                retry_after = max(1, int(entries[0] + window_seconds - now))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many failed authentication attempts; retry later",
                    headers={"Retry-After": str(retry_after)},
                )

    def record_failure(self, key: str, *, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            entries = self._failures[key]
            while entries and entries[0] <= cutoff:
                entries.popleft()
            entries.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


def hash_password(password: str) -> str:
    """Derive a salted scrypt password digest using Python standard library."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=16_384, r=8, p=1, dklen=32
    )
    return (
        f"scrypt$16384$8$1${base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(derived).decode('ascii')}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, n_str, r_str, p_str, salt_b64, digest_b64 = stored_hash.split("$", maxsplit=5)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(digest_b64.encode("ascii"))
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_str),
            r=int(r_str),
            p=int(p_str),
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except (ValueError, TypeError):
        return False


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def verify_secret(candidate: str, settings: Settings) -> bool:
    return hmac.compare_digest(candidate, settings.app_api_key.get_secret_value())


def issue_session(
    settings: Settings,
    *,
    subject: str = "dev-service-account",
    user_id: str | None = None,
    tenant_id: str | None = None,
    roles: tuple[str, ...] = BOOTSTRAP_ROLES,
    plant_id: str | None = None,
    zone_ids: tuple[str, ...] = (),
) -> tuple[str, str]:
    csrf_token = secrets.token_urlsafe(32)
    payload = _encode(
        json.dumps(
            {
                "sub": subject,
                "uid": user_id,
                "tenant_id": tenant_id or settings.tenant_id,
                "roles": [normalize_role_name(r) for r in roles],
                "plant_id": plant_id,
                "zone_ids": list(zone_ids),
                "exp": int(time.time()) + SESSION_TTL_SECONDS,
                "jti": str(uuid4()),
                "csrf": csrf_token,
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signature = hmac.new(
        settings.app_api_key.get_secret_value().encode("utf-8"),
        payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload}.{_encode(signature)}", csrf_token


def _record_oidc_failure_audit(
    request: Request, *, actor: str, action: str, target_id: str
) -> None:
    session_factory = getattr(request.app.state, "session_factory", None)
    settings: Settings = request.app.state.settings
    if session_factory is None:
        return
    try:
        with session_factory.begin() as audit_session:
            ensure_tenant_and_rbac(audit_session, settings.tenant_id)
            audit_session.add(
                AuditEvent(
                    tenant_id=settings.tenant_id,
                    actor=actor[:200],
                    action=action[:100],
                    target_id=target_id[:100],
                )
            )
    except SQLAlchemyError:
        logger.warning("Could not persist OIDC authentication failure audit event")


def _enforce_origin(request: Request, settings: Settings) -> None:
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        if origin is not None and origin not in settings.cors_origins:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Request origin is not allowed"
            )


def _authenticate_bearer_oidc(
    request: Request,
    bearer_token: str,
    settings: Settings,
    db_session: Session,
) -> AuthPrincipal:
    if settings.auth_mode == "local":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer OIDC authentication is disabled in local auth mode",
        )
    if not bearer_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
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
        user, db_roles, permissions, effective_tenant_id = resolve_or_provision_oidc_user(
            db_session,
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
                _record_oidc_failure_audit(
                    request,
                    actor=f"oidc:{client_host}",
                    action="auth.oidc.failed",
                    target_id=detail_text[:100],
                )
        raise

    rate_limiter.reset(rate_key)
    _enforce_origin(request, settings)
    request.state.session_id = claims.jti or f"oidc:{claims.issuer}:{claims.subject}"
    request.state.session_expires_at = claims.expires_at
    principal = AuthPrincipal(
        actor=user.username,
        user_id=user.id,
        tenant_id=effective_tenant_id,
        roles=db_roles,
        permissions=permissions,
        plant_id=claims.plant_id,
        zone_ids=claims.zone_ids,
    )
    request.state.principal = principal
    return principal


def require_principal(
    request: Request,
    session_cookie: Annotated[str | None, Security(SESSION_COOKIE_SECURITY)],
    db_session: Annotated[Session, Depends(get_session)],
) -> AuthPrincipal:
    settings: Settings = request.app.state.settings
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return _authenticate_bearer_oidc(request, auth_header[7:].strip(), settings, db_session)

    candidate = session_cookie or ""
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required"
        )
    try:
        payload, supplied_signature = candidate.split(".", maxsplit=1)
        expected_signature = _encode(
            hmac.new(
                settings.app_api_key.get_secret_value().encode("utf-8"),
                payload.encode("ascii"),
                hashlib.sha256,
            ).digest()
        )
        if not hmac.compare_digest(supplied_signature, expected_signature):
            raise ValueError("invalid signature")
        padded = payload + "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session; sign in again"
        ) from exc
    claims_tenant_id = claims.get("tenant_id") if isinstance(claims, dict) else None
    if (
        not isinstance(claims, dict)
        or not isinstance(claims.get("sub"), str)
        or not claims["sub"]
        or not isinstance(claims.get("exp"), int)
        or claims["exp"] <= int(time.time())
        or not isinstance(claims_tenant_id, str)
        or not claims_tenant_id.strip()
        or not isinstance(claims.get("jti"), str)
        or not isinstance(claims.get("csrf"), str)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired; sign in again"
        )
    if claims_tenant_id != settings.tenant_id and settings.auth_mode == "local":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired; sign in again"
        )
    try:
        session_id = str(UUID(claims["jti"]))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session; sign in again"
        ) from exc
    if session_id != claims["jti"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session; sign in again"
        )
    try:
        revoked = db_session.get(RevokedSession, session_id)
        if claims_tenant_id != settings.tenant_id:
            tenant = db_session.get(Tenant, claims_tenant_id)
            if tenant is None or tenant.status != "active":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Target tenant is inactive or unauthorized",
                )
        user_id = claims.get("uid")
        user_record: UserAccount | None = None
        if user_id is not None:
            user_record = (
                db_session.query(UserAccount)
                .options(
                    joinedload(UserAccount.role_assignments).joinedload(
                        UserRoleAssignment.role
                    )
                )
                .filter(UserAccount.id == str(user_id))
                .first()
            )
            if (
                user_record is None
                or user_record.tenant_id != claims_tenant_id
                or user_record.status != "active"
            ):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="User account is inactive or unavailable",
                )
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Session revocation state could not be checked")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session validation is temporarily unavailable",
        ) from exc
    if revoked is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked"
        )
    request.state.session_id = session_id
    request.state.session_expires_at = datetime.fromtimestamp(claims["exp"], UTC)
    _enforce_origin(request, settings)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        cookie_token = request.cookies.get(CSRF_COOKIE_NAME, "")
        header_token = request.headers.get(CSRF_HEADER_NAME, "")
        expected_token = claims["csrf"]
        if not (
            hmac.compare_digest(cookie_token, expected_token)
            and hmac.compare_digest(header_token, expected_token)
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed"
            )

    raw_roles = claims.get("roles")
    roles = (
        tuple(normalize_role_name(str(item)) for item in raw_roles if isinstance(item, str))
        if isinstance(raw_roles, list)
        else BOOTSTRAP_ROLES
    )
    if user_record is not None:
        db_assigned = tuple(
            sorted({normalize_role_name(a.role.name) for a in user_record.role_assignments})
        )
        if db_assigned:
            roles = db_assigned
    raw_plant = claims.get("plant_id")
    raw_zones = claims.get("zone_ids")
    principal = AuthPrincipal(
        actor=str(claims["sub"]),
        user_id=str(claims["uid"]) if isinstance(claims.get("uid"), str) else None,
        tenant_id=claims_tenant_id,
        roles=roles,
        permissions=permissions_for_roles(roles),
        plant_id=str(raw_plant) if isinstance(raw_plant, str) and raw_plant else None,
        zone_ids=tuple(str(z) for z in raw_zones if isinstance(z, str))
        if isinstance(raw_zones, list)
        else (),
    )
    request.state.principal = principal
    return principal


def require_session(
    principal: Annotated[AuthPrincipal, Depends(require_principal)],
) -> str:
    return principal.actor


def require_permissions(*required: str) -> Callable[[AuthPrincipal], AuthPrincipal]:
    needed = frozenset(required)

    def dependency(
        principal: Annotated[AuthPrincipal, Depends(require_principal)],
    ) -> AuthPrincipal:
        if not needed <= principal.permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions for this action",
            )
        return principal

    return dependency


def require_any_permission(*allowed: str) -> Callable[[AuthPrincipal], AuthPrincipal]:
    choices = frozenset(allowed)

    def dependency(
        principal: Annotated[AuthPrincipal, Depends(require_principal)],
    ) -> AuthPrincipal:
        if not (choices & principal.permissions):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions for this action",
            )
        return principal

    return dependency


def require_roles(*allowed_roles: str) -> Callable[[AuthPrincipal], AuthPrincipal]:
    allowed = frozenset(normalize_role_name(r) for r in allowed_roles)

    def dependency(
        principal: Annotated[AuthPrincipal, Depends(require_principal)],
    ) -> AuthPrincipal:
        if not (allowed & frozenset(principal.roles)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User role is not authorized for this resource",
            )
        return principal

    return dependency


def require_super_admin(
    principal: Annotated[AuthPrincipal, Depends(require_principal)],
) -> AuthPrincipal:
    if "platform_super_admin" not in principal.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin role is required for this resource",
        )
    return principal
