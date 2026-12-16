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
    issuer = settings.keycloak_issuer_url.strip().rstrip("/")
    issuer_base = ""
    issuer_realm = ""
    if "/realms/" in issuer:
        base_part, realm_part = issuer.split("/realms/", 1)
        issuer_base = base_part.rstrip("/")
        issuer_realm = realm_part.split("/", 1)[0].strip()
    base_url = settings.keycloak_admin_base_url.strip().rstrip("/") or issuer_base
    realm = settings.keycloak_realm.strip() or issuer_realm or "forgesight-prod"
    return base_url, realm


_ROLE_LEGACY_ALIASES: dict[str, tuple[str, ...]] = {
    "platform_super_admin": ("platform-admin",),
    "plant_admin": ("factory_admin", "plant_manager"),
    "machine_operator": ("operator",),
    "ml_engineer": ("ai_ml_engineer",),
    "compliance_auditor": ("auditor",),
}


def _fetch_or_create_realm_role(
    client: httpx2.Client,
    *,
    base_url: str,
    realm: str,
    role_name: str,
    headers: dict[str, str],
) -> dict[str, Any] | None:
    role_url = _validate_http_url(
        f"{base_url}/admin/realms/{quote(realm)}/roles/{quote(role_name)}"
    )
    role_resp = client.get(role_url, headers=headers)
    if role_resp.status_code == 200:
        rep = role_resp.json()
        return rep if isinstance(rep, dict) else None
    if role_resp.status_code == 404:
        roles_collection_url = _validate_http_url(f"{base_url}/admin/realms/{quote(realm)}/roles")
        create_role_resp = client.post(
            roles_collection_url,
            json={"name": role_name, "description": f"ForgeSight canonical role: {role_name}"},
            headers=headers,
        )
        if create_role_resp.status_code not in {200, 201, 409}:
            create_role_resp.raise_for_status()
        refetch = client.get(role_url, headers=headers)
        refetch.raise_for_status()
        rep = refetch.json()
        return rep if isinstance(rep, dict) else None
    role_resp.raise_for_status()
    return None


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

            role_reps: list[dict[str, Any]] = []
            primary_rep = _fetch_or_create_realm_role(
                client, base_url=base_url, realm=realm, role_name=role, headers=headers
            )
            if primary_rep is not None:
                role_reps.append(primary_rep)
            for alias_name in _ROLE_LEGACY_ALIASES.get(role, ()):
                alias_url = _validate_http_url(
                    f"{base_url}/admin/realms/{quote(realm)}/roles/{quote(alias_name)}"
                )
                alias_resp = client.get(alias_url, headers=headers)
                if alias_resp.status_code == 200:
                    alias_rep = alias_resp.json()
                    if isinstance(alias_rep, dict):
                        role_reps.append(alias_rep)
            if role_reps:
                mapping_url = _validate_http_url(
                    f"{users_endpoint}/{quote(kc_user_id)}/role-mappings/realm"
                )
                map_resp = client.post(mapping_url, json=role_reps, headers=headers)
                map_resp.raise_for_status()

            return KeycloakSyncResult(
                synced=True,
                keycloak_user_id=kc_user_id,
                status="synced",
                detail=f"Synced with Keycloak realm '{realm}'",
            )
    except (httpx2.ConnectError, httpx2.TimeoutException, OSError) as exc:
        logger.info("Keycloak Admin sync deferred (%s): %s", exc.__class__.__name__, exc)
        return KeycloakSyncResult(
            synced=False,
            keycloak_user_id=None,
            status="pending",
            detail=(
                f"Keycloak unreachable ({exc.__class__.__name__}); "
                "stored locally for deferred sync"
            ),
        )
    except (httpx2.HTTPStatusError, KeycloakSyncError, ValueError) as exc:
        logger.warning("Keycloak Admin sync failed (%s): %s", exc.__class__.__name__, exc)
        return KeycloakSyncResult(
            synced=False,
            keycloak_user_id=None,
            status="failed",
            detail=f"Keycloak sync error ({exc})",
        )
