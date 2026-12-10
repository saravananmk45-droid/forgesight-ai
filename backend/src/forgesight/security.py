"""Local single-operator authentication helpers."""

import base64
import hashlib
import hmac
import json
import time
from uuid import uuid4

from fastapi import HTTPException, Request, status

from forgesight.config import Settings

COOKIE_NAME = "forgesight_session"
SESSION_TTL_SECONDS = 8 * 60 * 60


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def verify_secret(candidate: str, settings: Settings) -> bool:
    return hmac.compare_digest(candidate, settings.app_api_key.get_secret_value())


def issue_session(settings: Settings) -> str:
    payload = _encode(
        json.dumps(
            {
                "sub": "local-operator",
                "exp": int(time.time()) + SESSION_TTL_SECONDS,
                "jti": str(uuid4()),
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signature = hmac.new(
        settings.app_api_key.get_secret_value().encode("utf-8"),
        payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload}.{_encode(signature)}"


def require_session(request: Request) -> str:
    settings: Settings = request.app.state.settings
    candidate = request.cookies.get(COOKIE_NAME, "")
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
        or claims["exp"] < int(time.time())
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired; sign in again"
        )
    return str(claims["sub"])
