"""Keycloak OIDC JWT/JWKS validation, role mapping, and external identity resolution."""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock
from typing import Any

import jwt
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from forgesight.config import Settings
from forgesight.models import (
    AuditEvent,
    ExternalIdentity,
    RevokedSession,
    Role,
    Tenant,
    UserAccount,
    UserRoleAssignment,
)
from forgesight.rbac import (
    ROLE_ALIASES,
    ROLE_PERMISSIONS,
    ensure_tenant_and_rbac,
    permissions_for_roles,
)

logger = logging.getLogger(__name__)

ALLOWED_JWT_ALGORITHMS: tuple[str, ...] = (
    "RS256",
    "RS384",
    "RS512",
    "ES256",
    "ES384",
    "ES512",
)
_KEYCLOAK_BUILTIN_IGNORED_ROLES: frozenset[str] = frozenset(
    {
        "offline_access",
        "uma_authorization",
        "default-roles-forgesight",
        "default-roles-forgesight-prod",
        "default-roles-master",
    }
)
_KEYCLOAK_ROLE_ALIASES: dict[str, str] = dict(ROLE_ALIASES)


@dataclass(frozen=True)
class VerifiedOIDCClaims:
    issuer: str
    subject: str
    email: str
    display_name: str
    username: str
    tenant_id: str | None
    roles: tuple[str, ...]
    jti: str | None
    expires_at: datetime
    plant_id: str | None = None
    zone_ids: tuple[str, ...] = ()


class JWKSCache:
    """Thread-safe TTL cache for OIDC JWKS public keys with rotation refresh support."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._keys_by_url: dict[str, tuple[float, dict[str, Any]]] = {}

    def clear(self) -> None:
        with self._lock:
            self._keys_by_url.clear()

    def _fetch(self, jwks_url: str) -> dict[str, Any]:
        request = urllib.request.Request(
            jwks_url,
            headers={"Accept": "application/json", "User-Agent": "ForgeSight-OIDC/1.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=5.0) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
            logger.warning("Failed to fetch JWKS from %s: %s", jwks_url, exc.__class__.__name__)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Identity provider signing keys are temporarily unavailable",
            ) from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("keys"), list):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Identity provider returned invalid JWKS metadata",
            )
        return payload

    def get_signing_key(
        self, jwks_url: str, kid: str | None, *, ttl_seconds: int
    ) -> Any:
        now = time.monotonic()
        with self._lock:
            cached = self._keys_by_url.get(jwks_url)
            if cached is not None and (now - cached[0]) < ttl_seconds:
                matched = self._match_key(cached[1], kid)
                if matched is not None:
                    return matched

        # Cache miss, TTL expired, or unknown kid (key rotation) -> refresh synchronously.
        jwks_doc = self._fetch(jwks_url)
        with self._lock:
            self._keys_by_url[jwks_url] = (now, jwks_doc)
        matched = self._match_key(jwks_doc, kid)
        if matched is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token signing key is unrecognized",
            )
        return matched

    @staticmethod
    def _match_key(jwks_doc: dict[str, Any], kid: str | None) -> Any | None:
        keys = jwks_doc.get("keys", [])
        if kid:
            for jwk_dict in keys:
                if isinstance(jwk_dict, dict) and jwk_dict.get("kid") == kid:
                    return jwt.PyJWK.from_dict(jwk_dict).key
            return None
        if len(keys) == 1 and isinstance(keys[0], dict):
            return jwt.PyJWK.from_dict(keys[0]).key
        return None


def map_keycloak_roles(raw_roles: list[str]) -> tuple[str, ...]:
    filtered = [
        _KEYCLOAK_ROLE_ALIASES.get(r, r)
        for r in raw_roles
        if r not in _KEYCLOAK_BUILTIN_IGNORED_ROLES
    ]
    explicit_unknown = [r for r in filtered if r not in ROLE_PERMISSIONS]
    mapped = sorted({r for r in filtered if r in ROLE_PERMISSIONS})
    if not mapped or explicit_unknown:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token lacks valid mapped ForgeSight roles or contains unapproved role claims",
        )
    return tuple(mapped)


def _extract_roles(claims: dict[str, Any], client_id: str) -> tuple[str, ...]:
    raw_roles: list[str] = []
    realm_access = claims.get("realm_access")
    if isinstance(realm_access, dict) and isinstance(realm_access.get("roles"), list):
        raw_roles.extend(str(item) for item in realm_access["roles"] if isinstance(item, str))

    resource_access = claims.get("resource_access")
    if isinstance(resource_access, dict):
        client_access = resource_access.get(client_id)
        if isinstance(client_access, dict) and isinstance(client_access.get("roles"), list):
            raw_roles.extend(str(item) for item in client_access["roles"] if isinstance(item, str))

    top_roles = claims.get("roles")
    if isinstance(top_roles, list):
        raw_roles.extend(str(item) for item in top_roles if isinstance(item, str))

    return map_keycloak_roles(raw_roles)


def verify_oidc_jwt(
    token: str,
    settings: Settings,
    jwks_cache: JWKSCache,
) -> VerifiedOIDCClaims:
    """Validate an OIDC JWT using JWKS with iss, aud, alg, exp, email, and role checks."""
    issuer = settings.keycloak_issuer_url.strip().rstrip("/")
    jwks_url = settings.resolved_jwks_url
    accepted_audiences = settings.accepted_audiences
    if not issuer or not jwks_url or not accepted_audiences:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Keycloak OIDC validation is not configured",
        )

    try:
        unverified_header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token header",
        ) from exc

    alg = unverified_header.get("alg")
    if not isinstance(alg, str) or alg not in ALLOWED_JWT_ALGORITHMS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unsupported token signing algorithm",
        )

    kid = unverified_header.get("kid")
    signing_key = jwks_cache.get_signing_key(
        jwks_url,
        kid if isinstance(kid, str) else None,
        ttl_seconds=settings.keycloak_jwks_cache_ttl_seconds,
    )

    try:
        decoded = jwt.decode(
            token,
            key=signing_key,
            algorithms=list(ALLOWED_JWT_ALGORITHMS),
            issuer=issuer,
            audience=accepted_audiences,
            options={
                "require": ["exp", "iss", "sub"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_nbf": True,
                "verify_iat": True,
                "verify_iss": True,
                "verify_aud": True,
            },
            leeway=10,
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token has expired",
        ) from exc
    except (jwt.InvalidIssuerError, jwt.InvalidAudienceError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token issuer or audience mismatch",
        ) from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token signature or claims",
        ) from exc

    email_verified = decoded.get("email_verified")
    email = decoded.get("email")
    if email_verified is not True or not isinstance(email, str) or not email.strip():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verified email address is required",
        )

    roles = _extract_roles(decoded, settings.keycloak_client_id)
    sub = str(decoded["sub"])
    preferred_username = decoded.get("preferred_username") or email
    display_name = decoded.get("name") or str(preferred_username)
    raw_tenant = decoded.get("tenant_id")
    tenant_id = (
        str(raw_tenant).strip()
        if isinstance(raw_tenant, str) and raw_tenant.strip()
        else None
    )
    raw_jti = decoded.get("jti")
    jti = str(raw_jti) if isinstance(raw_jti, str) and raw_jti else None
    raw_plant = decoded.get("plant_id")
    plant_id = (
        str(raw_plant).strip()
        if isinstance(raw_plant, str) and raw_plant.strip()
        else None
    )
    raw_zones = decoded.get("zone_ids")
    zone_ids: tuple[str, ...] = (
        tuple(str(z).strip() for z in raw_zones if isinstance(z, str) and z.strip())
        if isinstance(raw_zones, list)
        else ()
    )
    exp_ts = int(decoded["exp"])

    return VerifiedOIDCClaims(
        issuer=issuer,
        subject=sub,
        email=email.strip().lower(),
        display_name=str(display_name)[:200],
        username=str(preferred_username).strip()[:100],
        tenant_id=tenant_id,
        roles=roles,
        jti=jti,
        expires_at=datetime.fromtimestamp(exp_ts, UTC),
        plant_id=plant_id,
        zone_ids=zone_ids,
    )


def _sync_user_roles(
    session: Session,
    *,
    user: UserAccount,
    tenant_id: str,
    target_roles: tuple[str, ...],
    assigned_by: str,
) -> tuple[str, ...]:
    existing_by_name = {a.role.name: a for a in user.role_assignments}
    target_set = set(target_roles)
    existing_set = set(existing_by_name.keys())
    if existing_set == target_set:
        return tuple(sorted(target_set))

    for stale_name, assignment in list(existing_by_name.items()):
        if stale_name not in target_set:
            session.delete(assignment)
    missing_names = sorted(target_set - existing_set)
    if missing_names:
        role_rows = {
            r.name: r
            for r in session.scalars(select(Role).where(Role.name.in_(missing_names))).all()
        }
        for role_name in missing_names:
            session.add(
                UserRoleAssignment(
                    tenant_id=tenant_id,
                    user_id=user.id,
                    role_id=role_rows[role_name].id,
                    assigned_by=assigned_by,
                )
            )
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor=user.username,
            action="auth.roles.synced",
            target_id=user.id,
        )
    )
    return tuple(sorted(target_set))


def resolve_effective_tenant(
    session: Session,
    *,
    claims: VerifiedOIDCClaims,
    configured_tenant_id: str,
) -> str:
    effective_tenant_id = claims.tenant_id or configured_tenant_id
    if effective_tenant_id == configured_tenant_id:
        ensure_tenant_and_rbac(session, configured_tenant_id)
        session.flush()
    tenant = session.get(Tenant, effective_tenant_id)
    if claims.tenant_id is not None and tenant is None:
        session.add(
            AuditEvent(
                tenant_id=configured_tenant_id,
                actor=claims.email,
                action="auth.oidc.tenant_denied",
                target_id=claims.tenant_id,
            )
        )
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token tenant is unauthorized or unknown",
        )
    if tenant is not None and tenant.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Target tenant is inactive",
        )
    ensure_tenant_and_rbac(session, effective_tenant_id)
    session.flush()
    return effective_tenant_id


def resolve_or_provision_oidc_user(
    session: Session,
    *,
    claims: VerifiedOIDCClaims,
    configured_tenant_id: str,
) -> tuple[UserAccount, tuple[str, ...], frozenset[str], str]:
    """Resolve ExternalIdentity -> active tenant-scoped UserAccount, or JIT-provision safely."""
    if claims.jti:
        revoked = session.get(RevokedSession, claims.jti)
        if revoked is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token session has been revoked",
            )

    effective_tenant_id = resolve_effective_tenant(
        session, claims=claims, configured_tenant_id=configured_tenant_id
    )

    ext = (
        session.scalars(
            select(ExternalIdentity)
            .options(
                joinedload(ExternalIdentity.user)
                .joinedload(UserAccount.role_assignments)
                .joinedload(UserRoleAssignment.role)
            )
            .where(
                ExternalIdentity.issuer == claims.issuer,
                ExternalIdentity.subject == claims.subject,
            )
        )
        .unique()
        .first()
    )

    if ext is not None:
        if ext.tenant_id != effective_tenant_id:
            session.add(
                AuditEvent(
                    tenant_id=ext.tenant_id,
                    actor=claims.email,
                    action="auth.oidc.tenant_denied",
                    target_id=effective_tenant_id,
                )
            )
            session.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-tenant identity mismatch denied",
            )
        user = ext.user
        if user.status != "active":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account is disabled or locked",
            )
        ext.last_authenticated_at = datetime.now(UTC)
        user.email_verified = True
        db_roles = _sync_user_roles(
            session,
            user=user,
            tenant_id=effective_tenant_id,
            target_roles=claims.roles,
            assigned_by="keycloak-oidc",
        )
        session.commit()
        return user, db_roles, permissions_for_roles(db_roles), effective_tenant_id

    # Check if an existing active user with the same email already lives in this tenant.
    existing_user = (
        session.scalars(
            select(UserAccount)
            .options(joinedload(UserAccount.role_assignments).joinedload(UserRoleAssignment.role))
            .where(
                UserAccount.tenant_id == effective_tenant_id,
                UserAccount.email == claims.email,
            )
        )
        .unique()
        .first()
    )
    if existing_user is not None:
        if existing_user.status != "active":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account is disabled or locked",
            )
        existing_user.email_verified = True
        session.add(
            ExternalIdentity(
                tenant_id=effective_tenant_id,
                user_id=existing_user.id,
                provider="keycloak",
                issuer=claims.issuer,
                subject=claims.subject,
                email_at_link=claims.email,
                last_authenticated_at=datetime.now(UTC),
            )
        )
        session.add(
            AuditEvent(
                tenant_id=effective_tenant_id,
                actor=existing_user.username,
                action="auth.oidc.linked",
                target_id=existing_user.id,
            )
        )
        db_roles = _sync_user_roles(
            session,
            user=existing_user,
            tenant_id=effective_tenant_id,
            target_roles=claims.roles,
            assigned_by="keycloak-oidc",
        )
        session.commit()
        return existing_user, db_roles, permissions_for_roles(db_roles), effective_tenant_id

    # Provision new external user account cleanly without local password credentials.
    role_rows = {
        r.name: r for r in session.scalars(select(Role).where(Role.name.in_(claims.roles))).all()
    }
    user = UserAccount(
        tenant_id=effective_tenant_id,
        username=claims.username,
        email=claims.email,
        display_name=claims.display_name,
        email_verified=True,
        password_hash="!keycloak-external-identity",
        status="active",
    )
    session.add(user)
    session.flush()
    for role_name in claims.roles:
        session.add(
            UserRoleAssignment(
                tenant_id=effective_tenant_id,
                user_id=user.id,
                role_id=role_rows[role_name].id,
                assigned_by="keycloak-oidc",
            )
        )
    session.add(
        ExternalIdentity(
            tenant_id=effective_tenant_id,
            user_id=user.id,
            provider="keycloak",
            issuer=claims.issuer,
            subject=claims.subject,
            email_at_link=claims.email,
            last_authenticated_at=datetime.now(UTC),
        )
    )
    session.add(
        AuditEvent(
            tenant_id=effective_tenant_id,
            actor=user.username,
            action="auth.oidc.provisioned",
            target_id=user.id,
        )
    )
    session.commit()
    return user, claims.roles, permissions_for_roles(claims.roles), effective_tenant_id
