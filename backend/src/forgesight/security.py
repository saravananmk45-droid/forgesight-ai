"""Local single-operator authentication helpers."""

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyCookie
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from forgesight.config import Settings
from forgesight.db import get_session
from forgesight.models import RevokedSession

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


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def verify_secret(candidate: str, settings: Settings) -> bool:
    return hmac.compare_digest(candidate, settings.app_api_key.get_secret_value())


def issue_session(settings: Settings) -> tuple[str, str]:
    csrf_token = secrets.token_urlsafe(32)
    payload = _encode(
        json.dumps(
            {
                "sub": "local-operator",
                "tenant_id": settings.tenant_id,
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


def require_session(
    request: Request,
    session_cookie: Annotated[str | None, Security(SESSION_COOKIE_SECURITY)],
    db_session: Annotated[Session, Depends(get_session)],
) -> str:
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
        or claims.get("sub") != "local-operator"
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
    return str(claims["sub"])
