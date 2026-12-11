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
from sqlalchemy.orm import Session

from forgesight.config import Settings
from forgesight.db import get_session
from forgesight.models import RevokedSession, UserAccount
from forgesight.rbac import BOOTSTRAP_ROLES, permissions_for_roles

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
    subject: str = "local-operator",
    user_id: str | None = None,
    roles: tuple[str, ...] = BOOTSTRAP_ROLES,
) -> tuple[str, str]:
    csrf_token = secrets.token_urlsafe(32)
    payload = _encode(
        json.dumps(
            {
                "sub": subject,
                "uid": user_id,
                "tenant_id": settings.tenant_id,
                "roles": list(roles),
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


def require_principal(
    request: Request,
    session_cookie: Annotated[str | None, Security(SESSION_COOKIE_SECURITY)],
    db_session: Annotated[Session, Depends(get_session)],
) -> AuthPrincipal:
    settings: Settings = request.app.state.settings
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
    if (
        not isinstance(claims, dict)
        or not isinstance(claims.get("sub"), str)
        or not claims["sub"]
        or not isinstance(claims.get("exp"), int)
        or claims["exp"] <= int(time.time())
        or claims.get("tenant_id") != settings.tenant_id
        or not isinstance(claims.get("jti"), str)
        or not isinstance(claims.get("csrf"), str)
    ):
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
        user_id = claims.get("uid")
        if user_id is not None:
            user = db_session.get(UserAccount, str(user_id))
            if user is None or user.tenant_id != settings.tenant_id or user.status != "active":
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
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        if origin is not None and origin not in settings.cors_origins:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Request origin is not allowed"
            )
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
        tuple(str(item) for item in raw_roles if isinstance(item, str))
        if isinstance(raw_roles, list)
        else BOOTSTRAP_ROLES
    )
    principal = AuthPrincipal(
        actor=str(claims["sub"]),
        user_id=str(claims["uid"]) if isinstance(claims.get("uid"), str) else None,
        tenant_id=settings.tenant_id,
        roles=roles,
        permissions=permissions_for_roles(roles),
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
