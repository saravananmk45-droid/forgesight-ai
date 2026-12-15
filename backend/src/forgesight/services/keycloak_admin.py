"""Keycloak Admin REST API client for synchronizing provisioned users and realm roles."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode

import httpx2

from forgesight.config import Settings

logger = logging.getLogger(__name__)


class KeycloakSyncError(RuntimeError):
    """Raised when Keycloak Admin REST responses violate expected structure."""

    @classmethod
    def invalid_scheme(cls) -> KeycloakSyncError:
        return cls("Invalid Keycloak scheme")

    @classmethod
    def missing_password(cls) -> KeycloakSyncError:
        return cls("Missing KEYCLOAK_ADMIN_PASSWORD")

    @classmethod
    def missing_token(cls) -> KeycloakSyncError:
        return cls("Missing access_token")


@dataclass(frozen=True, slots=True)
class KeycloakSyncResult:
    synced: bool
    keycloak_user_id: str | None
    status: str  # "synced" | "pending" | "failed"
    detail: str


def _resolve_keycloak_admin_base(settings: Settings) -> tuple[str, str]:
    realm = (settings.keycloak_realm or "forgesight-prod").strip()
    if settings.keycloak_admin_base_url.strip():
        return settings.keycloak_admin_base_url.strip().rstrip("/"), realm
    issuer = settings.keycloak_issuer_url.strip().rstrip("/")
    if "/realms/" in issuer:
        base, realm_part = issuer.split("/realms/", 1)
        extracted_realm = realm_part.split("/", 1)[0].strip() or realm
        return base.rstrip("/"), extracted_realm
    return "", realm


def _validate_http_url(url: str) -> str:
    if not url.startswith(("https://", "http://")):
        raise KeycloakSyncError.invalid_scheme()
    return url


def _split_name(full_name: str) -> tuple[str, str]:
    parts = [p for p in full_name.strip().split(" ") if p]
    if not parts:
        return ("ForgeSight", "User")
    if len(parts) == 1:
        return (parts[0], "User")
    return (parts[0], " ".join(parts[1:]))


def _obtain_admin_token(client: httpx2.Client, base_url: str, settings: Settings) -> str:
    admin_password = (
        settings.keycloak_admin_password.get_secret_value()
        if settings.keycloak_admin_password is not None
        else ""
    )
    if not admin_password:
        raise KeycloakSyncError.missing_password()
    token_url = _validate_http_url(
        f"{base_url}/realms/master/protocol/openid-connect/token"
    )
    resp = client.post(
        token_url,
        content=urlencode(
            {
                "grant_type": "password",
                "client_id": "admin-cli",
                "username": settings.keycloak_admin_username or "admin",
                "password": admin_password,
            }
        ),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
    )
    resp.raise_for_status()
    payload = resp.json()
    token = payload.get("access_token") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        raise KeycloakSyncError.missing_token()
    return token


def provision_keycloak_user(
    *,
    email: str,
    username: str,
    full_name: str,
    role: str,
    tenant_id: str,
    plant_id: str | None,
    zone_ids: list[str],
    department: str | None,
    shift: str | None,
    settings: Settings,
    password: str | None = None,
    sync_override: Any | None = None,
) -> KeycloakSyncResult:
    """Create/sync user and realm role in Keycloak; degrade cleanly if offline."""
    if sync_override is not None:
        res = sync_override(
            email=email,
            username=username,
            full_name=full_name,
            role=role,
            tenant_id=tenant_id,
            plant_id=plant_id,
            zone_ids=zone_ids,
        )
        if isinstance(res, KeycloakSyncResult):
            return res
        kc_id = str(res) if res else None
        return KeycloakSyncResult(
            synced=bool(kc_id),
            keycloak_user_id=kc_id,
            status="synced" if kc_id else "pending",
            detail="Synchronized via Keycloak Admin hook",
        )

    base_url, realm = _resolve_keycloak_admin_base(settings)
    if not base_url or not base_url.startswith(("https://", "http://")):
        return KeycloakSyncResult(
            synced=False,
            keycloak_user_id=None,
            status="pending",
            detail="Keycloak Admin URL not configured; persisted locally in pending sync queue",
        )

    first_name, last_name = _split_name(full_name)
    try:
        with httpx2.Client(timeout=6.0) as client:
            token = _obtain_admin_token(client, base_url, settings)
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            }
            attributes: dict[str, list[str]] = {
                "tenant_id": [tenant_id],
                "plant_id": [plant_id or "PLANT-01"],
                "zone_ids": zone_ids or ["ZONE-STAMP-01"],
            }
            if department:
                attributes["department"] = [department]
            if shift:
                attributes["shift"] = [shift]

            user_payload: dict[str, Any] = {
                "username": username,
                "email": email,
                "firstName": first_name,
                "lastName": last_name,
                "enabled": True,
                "emailVerified": True,
                "attributes": attributes,
            }
            if password:
                user_payload["credentials"] = [
                    {"type": "password", "value": password, "temporary": False}
                ]

            kc_user_id: str | None = None
            users_endpoint = _validate_http_url(f"{base_url}/admin/realms/{quote(realm)}/users")
            create_resp = client.post(users_endpoint, json=user_payload, headers=headers)
            if create_resp.status_code in {200, 201}:
                location = create_resp.headers.get("location", "")
                if location:
                    kc_user_id = location.rstrip("/").rsplit("/", 1)[-1]
            elif create_resp.status_code != 409:
                create_resp.raise_for_status()

            if not kc_user_id:
                lookup_resp = client.get(
                    f"{users_endpoint}?{urlencode({'email': email, 'exact': 'true'})}",
                    headers=headers,
                )
                lookup_resp.raise_for_status()
                found = lookup_resp.json()
                if isinstance(found, list) and found and isinstance(found[0], dict):
                    kc_user_id = str(found[0].get("id") or "") or None

            if not kc_user_id:
                return KeycloakSyncResult(
                    synced=False,
                    keycloak_user_id=None,
                    status="failed",
                    detail="Keycloak user created/checked but user UUID could not be resolved",
                )

            role_url = _validate_http_url(
                f"{base_url}/admin/realms/{quote(realm)}/roles/{quote(role)}"
            )
            role_resp = client.get(role_url, headers=headers)
            role_resp.raise_for_status()
            role_rep = role_resp.json()
            if isinstance(role_rep, dict):
                mapping_url = _validate_http_url(
                    f"{users_endpoint}/{quote(kc_user_id)}/role-mappings/realm"
                )
                map_resp = client.post(mapping_url, json=[role_rep], headers=headers)
                map_resp.raise_for_status()

            return KeycloakSyncResult(
                synced=True,
                keycloak_user_id=kc_user_id,
                status="synced",
                detail=f"Synced with Keycloak realm {realm}",
            )
    except (httpx2.HTTPError, KeycloakSyncError, OSError, ValueError) as exc:
        logger.info("Keycloak Admin sync deferred (%s): %s", exc.__class__.__name__, exc)
        return KeycloakSyncResult(
            synced=False,
            keycloak_user_id=None,
            status="pending",
            detail=f"Keycloak offline ({exc.__class__.__name__}); stored locally for deferred sync",
        )
