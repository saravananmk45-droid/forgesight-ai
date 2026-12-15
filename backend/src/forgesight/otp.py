"""Confidential Keycloak credential verification, Email OTP lifecycle, and SMTP delivery."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import smtplib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from typing import Literal

import httpx2
from dotenv import dotenv_values
from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from forgesight.config import Settings
from forgesight.models import AuditEvent, OtpChallenge, OtpConfiguration, OtpLockout
from forgesight.oidc import VerifiedOIDCClaims, map_keycloak_roles
from forgesight.services.email_templates import build_otp_email_bodies

logger = logging.getLogger(__name__)
_REPO_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class KeycloakCredentialResult:
    claims: VerifiedOIDCClaims


def _read_dev_keycloak_local(settings: Settings) -> dict[str, str]:
    if settings.app_env != "development":
        return {}
    kc_env = _REPO_ROOT / ".env.keycloak.local"
    if not kc_env.is_file():
        return {}
    raw = dotenv_values(kc_env)
    return {k: str(v) for k, v in raw.items() if isinstance(k, str) and v is not None}


def _resolve_backend_client_secret(settings: Settings) -> str:
    if settings.keycloak_client_secret is not None:
        return settings.keycloak_client_secret.get_secret_value()
    local_vals = _read_dev_keycloak_local(settings)
    return local_vals.get("KEYCLOAK_CLIENT_SECRET", "").strip()


def _resolve_smtp_settings(settings: Settings) -> tuple[str, int, str, str, str, bool]:
    local_vals = _read_dev_keycloak_local(settings)
    if settings.keycloak_smtp_host.strip():
        host = settings.keycloak_smtp_host.strip()
        port = settings.keycloak_smtp_port
        user = settings.keycloak_smtp_user.strip()
        from_addr = settings.keycloak_smtp_from.strip() or user or "alerts@forgesight.local"
        password = (
            settings.keycloak_smtp_password.get_secret_value()
            if settings.keycloak_smtp_password is not None
            else ""
        ).replace(" ", "")
        return host, port, user, from_addr, password, settings.keycloak_smtp_use_tls

    local_kc_host = local_vals.get("KEYCLOAK_SMTP_HOST", "").strip()
    if local_kc_host:
        port_raw = local_vals.get("KEYCLOAK_SMTP_PORT", "")
        port = int(port_raw) if port_raw.isdigit() else settings.keycloak_smtp_port
        user = local_vals.get("KEYCLOAK_SMTP_USER", "").strip()
        from_addr = (
            local_vals.get("KEYCLOAK_SMTP_FROM", "").strip() or user or "alerts@forgesight.local"
        )
        password = local_vals.get("KEYCLOAK_SMTP_PASSWORD", "").replace(" ", "")
        return local_kc_host, port, user, from_addr, password, settings.keycloak_smtp_use_tls

    host = settings.smtp_host.strip()
    user = settings.smtp_user.strip()
    from_addr = settings.smtp_from.strip() or user or "alerts@forgesight.local"
    password = (
        settings.smtp_password.get_secret_value() if settings.smtp_password is not None else ""
    ).replace(" ", "")
    return host, settings.smtp_port, user, from_addr, password, settings.smtp_use_tls


def mask_email(email: str) -> str:
    local, _, domain = email.strip().partition("@")
    if not domain:
        return "***"
    if len(local) <= 2:
        masked_local = local[0] + "*" if local else "*"
    else:
        masked_local = f"{local[0]}{'*' * min(4, len(local) - 2)}{local[-1]}"
    return f"{masked_local}@{domain}"


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def get_or_create_otp_config(session: Session) -> OtpConfiguration:
    cfg = session.get(OtpConfiguration, "default")
    if cfg is None:
        cfg = OtpConfiguration(
            id="default",
            otp_expiry_seconds=300,
            resend_cooldown_seconds=60,
            max_verification_attempts=3,
            lockout_duration_seconds=600,
            auto_unlock_enabled=True,
            updated_by="system",
        )
        session.add(cfg)
        session.flush()
    return cfg


def _otp_digest(
    *,
    challenge_id: str,
    keycloak_sub: str,
    otp_salt: str,
    otp_code: str,
    settings: Settings,
) -> str:
    key = settings.app_api_key.get_secret_value().encode()
    msg = f"{challenge_id}:{keycloak_sub}:{otp_salt}:{otp_code}".encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def verify_credentials_with_keycloak(
    email: str,
    password: str,
    settings: Settings,
    *,
    verifier_override: Callable[[str, str, Settings], KeycloakCredentialResult] | None = None,
) -> KeycloakCredentialResult:
    if verifier_override is not None:
        return verifier_override(email, password, settings)

    issuer = settings.keycloak_issuer_url.strip().rstrip("/")
    client_secret = _resolve_backend_client_secret(settings)
    if not issuer or not client_secret or not issuer.startswith(("https://", "http://")):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Keycloak confidential client authentication is not configured",
        )

    endpoint = f"{issuer}/forgesight-auth/verify-credentials"
    try:
        resp = httpx2.post(
            endpoint,
            json={"email": email.strip().lower(), "password": password},
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-ForgeSight-Client-Id": settings.keycloak_backend_client_id,
                "X-ForgeSight-Client-Secret": client_secret,
            },
            timeout=8.0,
        )
    except (httpx2.HTTPError, OSError, ValueError) as exc:
        logger.warning("Keycloak SPI call failed: %s", exc.__class__.__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity provider is temporarily unavailable",
        ) from exc

    if resp.status_code >= 400:
        detail = "Authentication failed"
        try:
            parsed_err = resp.json()
            if isinstance(parsed_err, dict) and isinstance(parsed_err.get("detail"), str):
                detail = parsed_err["detail"]
        except ValueError:
            pass
        if resp.status_code in {401, 403, 423}:
            raise HTTPException(status_code=resp.status_code, detail=detail)
        logger.warning("Keycloak SPI returned HTTP %s", resp.status_code)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity provider verification service is temporarily unavailable",
        )

    try:
        body = resp.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity provider returned an invalid verification payload",
        ) from exc

    if not isinstance(body, dict) or not isinstance(body.get("sub"), str):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity provider returned an invalid verification payload",
        )

    raw_roles = body.get("roles")
    if not isinstance(raw_roles, list):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Keycloak account lacks assigned roles",
        )
    mapped_roles = map_keycloak_roles([str(r) for r in raw_roles if isinstance(r, str)])
    verified_email = str(body.get("email") or email).strip().lower()
    if body.get("email_verified") is not True or not verified_email:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verified email address is required",
        )
    raw_tenant = body.get("tenant_id")
    tenant_id = (
        str(raw_tenant).strip()
        if isinstance(raw_tenant, str) and raw_tenant.strip()
        else None
    )
    username = str(body.get("username") or verified_email).strip()[:100]
    display_name = str(body.get("display_name") or username).strip()[:200]

    claims = VerifiedOIDCClaims(
        issuer=issuer,
        subject=str(body["sub"]),
        email=verified_email,
        display_name=display_name,
        username=username,
        tenant_id=tenant_id,
        roles=mapped_roles,
        jti=None,
        expires_at=datetime.now(UTC) + timedelta(hours=8),
    )
    return KeycloakCredentialResult(claims=claims)


def send_otp_email(
    *,
    to_email: str,
    otp_code: str,
    expiry_seconds: int,
    login_scope: Literal["workspace", "admin", "unified"],
    settings: Settings,
    sender_override: Callable[[str, str, int, str], None] | None = None,
    request_ip: str = "127.0.0.1",
    allow_dev_console_fallback: bool = False,
) -> None:
    if sender_override is not None:
        sender_override(to_email, otp_code, expiry_seconds, login_scope)
        return

    host, port, user, from_addr, password, use_tls = _resolve_smtp_settings(settings)
    expiry_minutes = max(1, round(expiry_seconds / 60))
    subject, plain_body, html_body = build_otp_email_bodies(
        otp_code=otp_code,
        recipient_email=to_email,
        expiry_minutes=expiry_minutes,
        request_ip=request_ip,
    )

    if not host or (not allow_dev_console_fallback and (not user or not password)):
        if allow_dev_console_fallback and settings.app_env != "production":
            logger.warning(
                "[FORGESIGHT LOCAL DEV OTP] Recipient=%s Code=%s ValidFor=%smin (no SMTP)",
                to_email,
                otp_code,
                expiry_minutes,
            )
            return
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email OTP delivery service is not configured",
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"ForgeSight AI <{from_addr}>"
    msg["To"] = to_email
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.ehlo()
            if use_tls:
                server.starttls()
                server.ehlo()
            if user and password:
                server.login(user, password)
            server.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        if allow_dev_console_fallback and settings.app_env != "production":
            logger.warning(
                "[FORGESIGHT LOCAL DEV OTP] SMTP unavailable (%s); Recipient=%s Code=%s (%smin)",
                exc.__class__.__name__,
                to_email,
                otp_code,
                expiry_minutes,
            )
            return
        logger.warning("Failed delivering OTP email via SMTP: %s", exc.__class__.__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not send verification email; check SMTP configuration and retry",
        ) from exc


def ensure_account_not_otp_locked(
    session: Session,
    *,
    email: str,
    config: OtpConfiguration,
    now: datetime,
) -> None:
    lockout = session.get(OtpLockout, email.lower())
    if lockout is None or lockout.locked_until is None:
        return
    locked_until = _as_utc(lockout.locked_until)
    if config.auto_unlock_enabled and now >= locked_until:
        lockout.locked_until = None
        lockout.failed_attempts_total = 0
        session.flush()
        return
    if now < locked_until or not config.auto_unlock_enabled:
        remaining = max(1, int((locked_until - now).total_seconds()))
        mins = (remaining + 59) // 60
        raise HTTPException(
            status_code=423,
            detail=(
                f"OTP authentication is locked due to failed attempts. "
                f"Retry in {mins} minute(s)."
            ),
            headers={"Retry-After": str(remaining)},
        )


def issue_email_otp_challenge(
    session: Session,
    *,
    claims: VerifiedOIDCClaims,
    effective_tenant_id: str,
    login_scope: Literal["workspace", "admin", "unified"],
    settings: Settings,
    sender_override: Callable[[str, str, int, str], None] | None = None,
    request_ip: str = "127.0.0.1",
    allow_dev_console_fallback: bool = False,
) -> tuple[OtpChallenge, OtpConfiguration]:
    now = datetime.now(UTC)
    config = get_or_create_otp_config(session)
    ensure_account_not_otp_locked(session, email=claims.email, config=config, now=now)

    # Enforce resend cooldown if an active non-consumed challenge exists for this user + scope.
    active_prior = session.scalar(
        select(OtpChallenge)
        .where(
            OtpChallenge.email == claims.email,
            OtpChallenge.login_scope == login_scope,
            OtpChallenge.consumed_at.is_(None),
            OtpChallenge.invalidated_at.is_(None),
            OtpChallenge.expires_at > now,
        )
        .order_by(OtpChallenge.created_at.desc())
    )
    if active_prior is not None:
        resend_at = _as_utc(active_prior.resend_available_at)
        if now < resend_at:
            wait_sec = max(1, int((resend_at - now).total_seconds()))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Please wait {wait_sec} second(s) before requesting "
                    f"another verification code."
                ),
                headers={"Retry-After": str(wait_sec)},
            )

    # Invalidate any unconsumed prior OTP challenges for this user + scope.
    session.execute(
        update(OtpChallenge)
        .where(
            OtpChallenge.email == claims.email,
            OtpChallenge.login_scope == login_scope,
            OtpChallenge.consumed_at.is_(None),
            OtpChallenge.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
    )

    otp_code = f"{secrets.randbelow(1_000_000):06d}"
    otp_salt = secrets.token_hex(16)
    challenge = OtpChallenge(
        keycloak_sub=claims.subject,
        email=claims.email,
        username=claims.username,
        display_name=claims.display_name,
        tenant_id=effective_tenant_id,
        roles_json=json.dumps(list(claims.roles)),
        login_scope=login_scope,
        otp_salt=otp_salt,
        otp_hash="",
        max_attempts=config.max_verification_attempts,
        attempts_used=0,
        expires_at=now + timedelta(seconds=config.otp_expiry_seconds),
        resend_available_at=now + timedelta(seconds=config.resend_cooldown_seconds),
        created_at=now,
    )
    session.add(challenge)
    session.flush()
    challenge.otp_hash = _otp_digest(
        challenge_id=challenge.id,
        keycloak_sub=claims.subject,
        otp_salt=otp_salt,
        otp_code=otp_code,
        settings=settings,
    )
    session.flush()

    send_otp_email(
        to_email=claims.email,
        otp_code=otp_code,
        expiry_seconds=config.otp_expiry_seconds,
        login_scope=login_scope,
        settings=settings,
        sender_override=sender_override,
        request_ip=request_ip,
        allow_dev_console_fallback=allow_dev_console_fallback,
    )
    return challenge, config


def resend_email_otp_challenge(
    session: Session,
    *,
    challenge_id: str,
    login_scope: Literal["workspace", "admin", "unified"],
    settings: Settings,
    sender_override: Callable[[str, str, int, str], None] | None = None,
    request_ip: str = "127.0.0.1",
    allow_dev_console_fallback: bool = False,
) -> tuple[OtpChallenge, OtpConfiguration]:
    now = datetime.now(UTC)
    prior = session.get(OtpChallenge, challenge_id)
    if prior is None or prior.login_scope != login_scope or prior.consumed_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Verification challenge is invalid or no longer active. Sign in again.",
        )
    if prior.invalidated_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "This verification code has been replaced or invalidated. "
                "Use the latest code or sign in again."
            ),
        )

    config = get_or_create_otp_config(session)
    ensure_account_not_otp_locked(session, email=prior.email, config=config, now=now)

    resend_at = _as_utc(prior.resend_available_at)
    if now < resend_at:
        wait_sec = max(1, int((resend_at - now).total_seconds()))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {wait_sec} second(s) before requesting another verification code.",
            headers={"Retry-After": str(wait_sec)},
        )

    roles_list = json.loads(prior.roles_json)
    claims = VerifiedOIDCClaims(
        issuer=settings.keycloak_issuer_url.strip().rstrip("/"),
        subject=prior.keycloak_sub,
        email=prior.email,
        display_name=prior.display_name,
        username=prior.username,
        tenant_id=prior.tenant_id,
        roles=tuple(str(r) for r in roles_list if isinstance(r, str)),
        jti=None,
        expires_at=now + timedelta(hours=8),
    )

    session.execute(
        update(OtpChallenge)
        .where(
            OtpChallenge.email == prior.email,
            OtpChallenge.login_scope == login_scope,
            OtpChallenge.consumed_at.is_(None),
            OtpChallenge.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
    )

    otp_code = f"{secrets.randbelow(1_000_000):06d}"
    otp_salt = secrets.token_hex(16)
    new_challenge = OtpChallenge(
        keycloak_sub=claims.subject,
        email=claims.email,
        username=claims.username,
        display_name=claims.display_name,
        tenant_id=prior.tenant_id,
        roles_json=prior.roles_json,
        login_scope=login_scope,
        otp_salt=otp_salt,
        otp_hash="",
        max_attempts=config.max_verification_attempts,
        attempts_used=0,
        expires_at=now + timedelta(seconds=config.otp_expiry_seconds),
        resend_available_at=now + timedelta(seconds=config.resend_cooldown_seconds),
        created_at=now,
    )
    session.add(new_challenge)
    session.flush()
    new_challenge.otp_hash = _otp_digest(
        challenge_id=new_challenge.id,
        keycloak_sub=claims.subject,
        otp_salt=otp_salt,
        otp_code=otp_code,
        settings=settings,
    )
    session.flush()

    send_otp_email(
        to_email=claims.email,
        otp_code=otp_code,
        expiry_seconds=config.otp_expiry_seconds,
        login_scope=login_scope,
        settings=settings,
        sender_override=sender_override,
        request_ip=request_ip,
        allow_dev_console_fallback=allow_dev_console_fallback,
    )
    return new_challenge, config


def verify_email_otp_challenge(
    session: Session,
    *,
    challenge_id: str,
    otp_code: str,
    login_scope: Literal["workspace", "admin", "unified"],
    settings: Settings,
) -> VerifiedOIDCClaims:
    now = datetime.now(UTC)
    challenge = session.get(OtpChallenge, challenge_id)
    if challenge is None or challenge.login_scope != login_scope:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or unknown verification session",
        )
    if challenge.consumed_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Verification code has already been used",
        )
    if challenge.invalidated_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Verification code is no longer valid; request a new code",
        )

    config = get_or_create_otp_config(session)
    ensure_account_not_otp_locked(session, email=challenge.email, config=config, now=now)

    if now > _as_utc(challenge.expires_at):
        challenge.invalidated_at = now
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Verification code has expired; request a new code",
        )

    expected = _otp_digest(
        challenge_id=challenge.id,
        keycloak_sub=challenge.keycloak_sub,
        otp_salt=challenge.otp_salt,
        otp_code=otp_code.strip(),
        settings=settings,
    )
    if not hmac.compare_digest(expected, challenge.otp_hash):
        challenge.attempts_used += 1
        lockout = session.get(OtpLockout, challenge.email)
        if lockout is None:
            lockout = OtpLockout(
                email=challenge.email,
                keycloak_sub=challenge.keycloak_sub,
                failed_attempts_total=0,
            )
            session.add(lockout)
        lockout.failed_attempts_total += 1
        lockout.last_failed_at = now

        if challenge.attempts_used >= challenge.max_attempts:
            challenge.invalidated_at = now
            lockout.locked_until = now + timedelta(seconds=config.lockout_duration_seconds)
            session.add(
                AuditEvent(
                    tenant_id=challenge.tenant_id,
                    actor=challenge.email,
                    action="auth.otp.locked",
                    target_id=challenge.id,
                )
            )
            session.commit()
            mins = max(1, (config.lockout_duration_seconds + 59) // 60)
            raise HTTPException(
                status_code=423,
                detail=(
                    f"Maximum verification attempts exceeded. Account authentication is locked for "
                    f"{mins} minute(s)."
                ),
                headers={"Retry-After": str(config.lockout_duration_seconds)},
            )

        remaining = challenge.max_attempts - challenge.attempts_used
        session.add(
            AuditEvent(
                tenant_id=challenge.tenant_id,
                actor=challenge.email,
                action="auth.otp.failed",
                target_id=challenge.id,
            )
        )
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Incorrect verification code. {remaining} attempt(s) remaining.",
        )

    challenge.consumed_at = now
    lockout = session.get(OtpLockout, challenge.email)
    if lockout is not None:
        lockout.locked_until = None
        lockout.failed_attempts_total = 0

    roles_list = json.loads(challenge.roles_json)
    return VerifiedOIDCClaims(
        issuer=settings.keycloak_issuer_url.strip().rstrip("/"),
        subject=challenge.keycloak_sub,
        email=challenge.email,
        display_name=challenge.display_name,
        username=challenge.username,
        tenant_id=challenge.tenant_id,
        roles=tuple(str(r) for r in roles_list if isinstance(r, str)),
        jti=None,
        expires_at=now + timedelta(hours=8),
    )


def issue_passwordless_otp_for_account(
    session: Session,
    *,
    keycloak_sub: str,
    email: str,
    username: str,
    display_name: str,
    tenant_id: str,
    roles: tuple[str, ...],
    settings: Settings,
    sender_override: Callable[[str, str, int, str], None] | None = None,
    request_ip: str = "127.0.0.1",
) -> tuple[OtpChallenge, OtpConfiguration]:
    """Issue a 6-digit passwordless OTP for a provisioned user account."""
    now = datetime.now(UTC)
    config = get_or_create_otp_config(session)
    normalized_email = email.strip().lower()
    ensure_account_not_otp_locked(session, email=normalized_email, config=config, now=now)

    active_prior = session.scalar(
        select(OtpChallenge)
        .where(
            OtpChallenge.email == normalized_email,
            OtpChallenge.login_scope == "unified",
            OtpChallenge.consumed_at.is_(None),
            OtpChallenge.invalidated_at.is_(None),
            OtpChallenge.expires_at > now,
        )
        .order_by(OtpChallenge.created_at.desc())
    )
    if active_prior is not None:
        resend_at = _as_utc(active_prior.resend_available_at)
        if now < resend_at:
            wait_sec = max(1, int((resend_at - now).total_seconds()))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Please wait {wait_sec} second(s) before requesting "
                    f"another verification code."
                ),
                headers={"Retry-After": str(wait_sec)},
            )

    session.execute(
        update(OtpChallenge)
        .where(
            OtpChallenge.email == normalized_email,
            OtpChallenge.login_scope == "unified",
            OtpChallenge.consumed_at.is_(None),
            OtpChallenge.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
    )

    otp_code = f"{secrets.randbelow(1_000_000):06d}"
    otp_salt = secrets.token_hex(16)
    challenge = OtpChallenge(
        keycloak_sub=keycloak_sub,
        email=normalized_email,
        username=username,
        display_name=display_name,
        tenant_id=tenant_id,
        roles_json=json.dumps(list(roles)),
        login_scope="unified",
        otp_salt=otp_salt,
        otp_hash="",
        max_attempts=config.max_verification_attempts,
        attempts_used=0,
        expires_at=now + timedelta(seconds=config.otp_expiry_seconds),
        resend_available_at=now + timedelta(seconds=config.resend_cooldown_seconds),
        created_at=now,
    )
    session.add(challenge)
    session.flush()
    challenge.otp_hash = _otp_digest(
        challenge_id=challenge.id,
        keycloak_sub=keycloak_sub,
        otp_salt=otp_salt,
        otp_code=otp_code,
        settings=settings,
    )
    session.flush()

    send_otp_email(
        to_email=normalized_email,
        otp_code=otp_code,
        expiry_seconds=config.otp_expiry_seconds,
        login_scope="unified",
        settings=settings,
        sender_override=sender_override,
        request_ip=request_ip,
        allow_dev_console_fallback=(settings.app_env != "production"),
    )
    return challenge, config

