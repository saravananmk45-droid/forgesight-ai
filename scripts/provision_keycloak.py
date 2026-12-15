"""Provision the local ForgeSight Keycloak realm, clients, RBAC roles, and Gmail SMTP.

Reads credentials strictly from `.env.keycloak.local` or process environment variables.
Never logs or exports passwords, SMTP credentials, or confidential client secrets.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

KC_BASE = "http://127.0.0.1:8180"
REALM_NAME = "forgesight"
FORGESIGHT_ROLES = [
    ("platform-admin", "Dedicated ForgeSight AI Platform Admin role across tenants"),
    ("platform_super_admin", "Platform provisioning and tenant governance"),
    ("factory_admin", "Plant configuration, asset hierarchy, and local user administration"),
    ("plant_manager", "Plant operations visibility, reports, and escalations"),
    ("quality_engineer", "Inspection policy, review dispositions, investigations, and approvals"),
    ("operator", "Station evidence submission, alert review, and local context assertion"),
    ("maintenance_engineer", "Machine telemetry, maintenance records, and drift investigation"),
    ("ai_ml_engineer", "Dataset provenance, model training, evaluation, and drift monitoring"),
    ("auditor", "Read-only quality, traceability, and compliance audit access"),
]


def _load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip()
    return values


def _http_json(
    method: str,
    url: str,
    *,
    token: str | None = None,
    payload: dict[str, Any] | list[Any] | None = None,
    form: dict[str, str] | None = None,
) -> tuple[int, Any]:
    headers: dict[str, str] = {}
    body: bytes | None = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = urllib.parse.urlencode(form).encode("utf-8")
    elif payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            if not raw:
                return resp.status, None
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        return exc.code, err_body


def _strip_secrets(obj: Any) -> Any:
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for key, value in obj.items():
            lowered = key.lower()
            if lowered in {"secret", "password", "credentials", "clientsecret"}:
                continue
            if key == "smtpServer" and isinstance(value, dict):
                smtp_clean = {k: v for k, v in value.items() if k.lower() != "password"}
                cleaned[key] = smtp_clean
                continue
            cleaned[key] = _strip_secrets(value)
        return cleaned
    if isinstance(obj, list):
        return [_strip_secrets(item) for item in obj]
    return obj


def _upsert_env_value(env_path: Path, key: str, value: str) -> None:
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    updated = False
    out: list[str] = []
    for line in lines:
        if line.strip().startswith(f"{key}="):
            out.append(f"{key}={value}")
            updated = True
        else:
            out.append(line)
    if not updated:
        out.append(f"{key}={value}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    env_path = repo_root / ".env.keycloak.local"
    local_env = _load_env_file(env_path)

    admin_user = os.environ.get("KC_BOOTSTRAP_ADMIN_USERNAME") or local_env.get(
        "KC_BOOTSTRAP_ADMIN_USERNAME", ""
    )
    admin_pass = os.environ.get("KC_BOOTSTRAP_ADMIN_PASSWORD") or local_env.get(
        "KC_BOOTSTRAP_ADMIN_PASSWORD", ""
    )
    if not admin_user or not admin_pass:
        raise RuntimeError("Bootstrap admin credentials missing from .env.keycloak.local/env")

    # 1. Authenticate bootstrap admin and verify console
    console_status, _ = _http_json("GET", f"{KC_BASE}/admin/master/console/")
    print(f"ADMIN_CONSOLE_STATUS={console_status}")

    status_code, token_data = _http_json(
        "POST",
        f"{KC_BASE}/realms/master/protocol/openid-connect/token",
        form={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": admin_user,
            "password": admin_pass,
        },
    )
    if status_code != 200 or not isinstance(token_data, dict) or "access_token" not in token_data:
        raise RuntimeError(f"Bootstrap admin login failed with HTTP {status_code}")
    admin_token = str(token_data["access_token"])
    print("BOOTSTRAP_ADMIN_LOGIN=OK")

    # Ensure bootstrap admin user has sender email so Keycloak testSMTPConnection can run
    smtp_host = local_env.get("KEYCLOAK_SMTP_HOST", "smtp.gmail.com")
    smtp_port = local_env.get("KEYCLOAK_SMTP_PORT", "587")
    smtp_user = local_env.get("KEYCLOAK_SMTP_USER", "")
    smtp_from = local_env.get("KEYCLOAK_SMTP_FROM", smtp_user)
    smtp_pass = (
        os.environ.get("KEYCLOAK_SMTP_PASSWORD")
        or local_env.get("KEYCLOAK_SMTP_PASSWORD", "")
    ).replace(" ", "")

    if smtp_from:
        _, admin_users = _http_json(
            "GET",
            f"{KC_BASE}/admin/realms/master/users?username={urllib.parse.quote(admin_user)}",
            token=admin_token,
        )
        if isinstance(admin_users, list) and admin_users:
            admin_rec = admin_users[0]
            if not admin_rec.get("email"):
                admin_rec["email"] = smtp_from
                admin_rec["emailVerified"] = True
                _http_json(
                    "PUT",
                    f"{KC_BASE}/admin/realms/master/users/{admin_rec['id']}",
                    token=admin_token,
                    payload=admin_rec,
                )

    # 2. Create or update the `forgesight` realm
    smtp_config: dict[str, Any] = {}
    if smtp_user and smtp_pass:
        smtp_config = {
            "host": smtp_host,
            "port": smtp_port,
            "from": smtp_from,
            "fromDisplayName": "ForgeSight AI",
            "replyTo": smtp_from,
            "starttls": "true",
            "ssl": "false",
            "auth": "true",
            "user": smtp_user,
            "password": smtp_pass,
        }

    realm_payload: dict[str, Any] = {
        "realm": REALM_NAME,
        "displayName": "ForgeSight AI",
        "enabled": True,
        "registrationAllowed": False,
        "registrationEmailAsUsername": True,
        "loginWithEmailAllowed": True,
        "duplicateEmailsAllowed": False,
        "resetPasswordAllowed": True,
        "verifyEmail": True,
        "editUsernameAllowed": False,
        "bruteForceProtected": True,
        "failureFactor": 5,
        "waitIncrementSeconds": 60,
        "maxFailureWaitSeconds": 900,
        "minimumQuickLoginWaitSeconds": 60,
        "quickLoginCheckMilliSeconds": 1000,
        "permanentLockout": False,
        "ssoSessionIdleTimeout": 1800,
        "ssoSessionMaxLifespan": 28800,
        "accessTokenLifespan": 300,
        "passwordPolicy": (
            "length(12) and upperCase(1) and lowerCase(1) and digits(1) "
            "and specialChars(1) and notUsername(undefined)"
        ),
        "otpPolicyType": "totp",
        "otpPolicyAlgorithm": "HmacSHA256",
        "otpPolicyDigits": 6,
        "otpPolicyPeriod": 30,
    }
    if smtp_config:
        realm_payload["smtpServer"] = smtp_config

    existing_status, _ = _http_json(
        "GET", f"{KC_BASE}/admin/realms/{REALM_NAME}", token=admin_token
    )
    if existing_status == 404:
        create_status, create_body = _http_json(
            "POST", f"{KC_BASE}/admin/realms", token=admin_token, payload=realm_payload
        )
        if create_status not in (200, 201, 204):
            raise RuntimeError(f"Failed creating realm {REALM_NAME}: {create_status} {create_body}")
        print(f"REALM_CREATED={REALM_NAME}")
    else:
        upd_status, upd_body = _http_json(
            "PUT", f"{KC_BASE}/admin/realms/{REALM_NAME}", token=admin_token, payload=realm_payload
        )
        if upd_status not in (200, 204):
            raise RuntimeError(f"Failed updating realm {REALM_NAME}: {upd_status} {upd_body}")
        print(f"REALM_UPDATED={REALM_NAME}")

    # Disable CONFIGURE_TOTP as default required action because ForgeSight uses Email OTP MFA
    totp_status, totp_data = _http_json(
        "GET",
        f"{KC_BASE}/admin/realms/{REALM_NAME}/authentication/required-actions/CONFIGURE_TOTP",
        token=admin_token,
    )
    if totp_status == 200 and isinstance(totp_data, dict):
        totp_data["enabled"] = False
        totp_data["defaultAction"] = False
        _http_json(
            "PUT",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/authentication/required-actions/CONFIGURE_TOTP",
            token=admin_token,
            payload=totp_data,
        )
        print("TOTP_REQUIRED_ACTION=DISABLED_FOR_EMAIL_OTP")

    _, realm_users = _http_json(
        "GET",
        f"{KC_BASE}/admin/realms/{REALM_NAME}/users?max=200",
        token=admin_token,
    )
    if isinstance(realm_users, list):
        for r_user in realm_users:
            actions = r_user.get("requiredActions") or []
            if "CONFIGURE_TOTP" in actions:
                r_user["requiredActions"] = [a for a in actions if a != "CONFIGURE_TOTP"]
                _http_json(
                    "PUT",
                    f"{KC_BASE}/admin/realms/{REALM_NAME}/users/{r_user['id']}",
                    token=admin_token,
                    payload=r_user,
                )

    # 3. Create canonical ForgeSight realm roles and remove any deprecated placeholder names
    for obsolete_role in ("tenant_admin", "inspector", "process_engineer", "ml_engineer"):
        _http_json(
            "DELETE",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/roles/{obsolete_role}",
            token=admin_token,
        )
    for role_name, description in FORGESIGHT_ROLES:
        r_status, _ = _http_json(
            "GET",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/roles/{role_name}",
            token=admin_token,
        )
        if r_status == 404:
            c_status, c_body = _http_json(
                "POST",
                f"{KC_BASE}/admin/realms/{REALM_NAME}/roles",
                token=admin_token,
                payload={"name": role_name, "description": description},
            )
            if c_status not in (200, 201, 204):
                raise RuntimeError(f"Failed creating role {role_name}: {c_status} {c_body}")
    print(f"REALM_ROLES_ENSURED={len(FORGESIGHT_ROLES)}")

    # 4. Create or update OIDC clients: forgesight-frontend & forgesight-backend
    _, clients_list = _http_json(
        "GET", f"{KC_BASE}/admin/realms/{REALM_NAME}/clients", token=admin_token
    )
    by_client_id = {c["clientId"]: c for c in clients_list if isinstance(c, dict)}

    frontend_client_payload: dict[str, Any] = {
        "clientId": "forgesight-frontend",
        "name": "ForgeSight AI Web Client",
        "protocol": "openid-connect",
        "enabled": True,
        "publicClient": True,
        "standardFlowEnabled": True,
        "implicitFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "serviceAccountsEnabled": False,
        "fullScopeAllowed": True,
        "redirectUris": [
            "http://127.0.0.1:5173/*",
            "http://localhost:5173/*",
        ],
        "webOrigins": [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ],
        "attributes": {
            "pkce.code.challenge.method": "S256",
            "post.logout.redirect.uris": "http://127.0.0.1:5173/*##http://localhost:5173/*",
        },
        "protocolMappers": [
            {
                "name": "forgesight-backend-audience",
                "protocol": "openid-connect",
                "protocolMapper": "oidc-audience-mapper",
                "consentRequired": False,
                "config": {
                    "included.client.audience": "forgesight-backend",
                    "id.token.claim": "true",
                    "access.token.claim": "true",
                    "introspection.token.claim": "true",
                },
            },
            {
                "name": "tenant-id-mapper",
                "protocol": "openid-connect",
                "protocolMapper": "oidc-usermodel-attribute-mapper",
                "consentRequired": False,
                "config": {
                    "user.attribute": "tenant_id",
                    "claim.name": "tenant_id",
                    "jsonType.label": "String",
                    "id.token.claim": "true",
                    "access.token.claim": "true",
                    "userinfo.token.claim": "true",
                },
            },
        ],
    }

    if "forgesight-frontend" in by_client_id:
        fc_uuid = by_client_id["forgesight-frontend"]["id"]
        # Update base client without wiping existing mappers; upsert mappers individually
        mappers = frontend_client_payload.pop("protocolMappers")
        _http_json(
            "PUT",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/clients/{fc_uuid}",
            token=admin_token,
            payload=frontend_client_payload,
        )
        _, existing_mappers = _http_json(
            "GET",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/clients/{fc_uuid}/protocol-mappers/models",
            token=admin_token,
        )
        existing_names = {m["name"] for m in existing_mappers} if isinstance(existing_mappers, list) else set()
        for mapper in mappers:
            if mapper["name"] not in existing_names:
                _http_json(
                    "POST",
                    f"{KC_BASE}/admin/realms/{REALM_NAME}/clients/{fc_uuid}/protocol-mappers/models",
                    token=admin_token,
                    payload=mapper,
                )
        print("CLIENT_UPDATED=forgesight-frontend")
    else:
        cs, cb = _http_json(
            "POST",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/clients",
            token=admin_token,
            payload=frontend_client_payload,
        )
        if cs not in (200, 201, 204):
            raise RuntimeError(f"Failed creating forgesight-frontend: {cs} {cb}")
        print("CLIENT_CREATED=forgesight-frontend")

    backend_client_payload: dict[str, Any] = {
        "clientId": "forgesight-backend",
        "name": "ForgeSight AI Backend Resource Server",
        "protocol": "openid-connect",
        "enabled": True,
        "publicClient": False,
        "clientAuthenticatorType": "client-secret",
        "standardFlowEnabled": False,
        "implicitFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "serviceAccountsEnabled": False,
        "bearerOnly": False,
    }
    if "forgesight-backend" in by_client_id:
        bc_uuid = by_client_id["forgesight-backend"]["id"]
        _http_json(
            "PUT",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/clients/{bc_uuid}",
            token=admin_token,
            payload=backend_client_payload,
        )
        print("CLIENT_UPDATED=forgesight-backend")
    else:
        cs, cb = _http_json(
            "POST",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/clients",
            token=admin_token,
            payload=backend_client_payload,
        )
        if cs not in (200, 201, 204):
            raise RuntimeError(f"Failed creating forgesight-backend: {cs} {cb}")
        _, clients_list = _http_json(
            "GET", f"{KC_BASE}/admin/realms/{REALM_NAME}/clients", token=admin_token
        )
        bc_uuid = next(c["id"] for c in clients_list if c["clientId"] == "forgesight-backend")
        print("CLIENT_CREATED=forgesight-backend")

    sec_status, sec_data = _http_json(
        "GET",
        f"{KC_BASE}/admin/realms/{REALM_NAME}/clients/{bc_uuid}/client-secret",
        token=admin_token,
    )
    if sec_status == 200 and isinstance(sec_data, dict) and sec_data.get("value"):
        _upsert_env_value(env_path, "KEYCLOAK_CLIENT_SECRET", str(sec_data["value"]))
        print("BACKEND_CLIENT_SECRET_STORED_IN_ENV_LOCAL=true")

    # 5. Test SMTP connection cleanly (never print credentials)
    if smtp_config:
        smtp_test_status, smtp_test_body = _http_json(
            "POST",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/testSMTPConnection",
            token=admin_token,
            payload=smtp_config,
        )
        if smtp_test_status in (200, 204):
            print("SMTP_TEST_DELIVERY=OK")
        else:
            print(f"SMTP_TEST_DELIVERY=FAILED_HTTP_{smtp_test_status}:{smtp_test_body}")
    else:
        print("SMTP_TEST_DELIVERY=SKIPPED_NO_PASSWORD")

    # 6. Verify OIDC discovery & JWKS endpoints for `forgesight`
    disc_status, disc_json = _http_json(
        "GET", f"{KC_BASE}/realms/{REALM_NAME}/.well-known/openid-configuration"
    )
    jwks_status, jwks_json = _http_json(
        "GET", f"{KC_BASE}/realms/{REALM_NAME}/protocol/openid-connect/certs"
    )
    print(f"OIDC_DISCOVERY_STATUS={disc_status}")
    if isinstance(disc_json, dict):
        print(f"OIDC_ISSUER={disc_json.get('issuer')}")
    print(f"OIDC_JWKS_STATUS={jwks_status}")
    if isinstance(jwks_json, dict):
        print(f"OIDC_JWKS_KEYS={len(jwks_json.get('keys', []))}")

    # 7. Export sanitized realm configuration (ZERO secrets!)
    exp_status, exp_data = _http_json(
        "POST",
        f"{KC_BASE}/admin/realms/{REALM_NAME}/partial-export?exportClients=true&exportGroupsAndRoles=true",
        token=admin_token,
    )
    if exp_status != 200 or not isinstance(exp_data, dict):
        raise RuntimeError(f"Realm export failed: HTTP {exp_status}")

    sanitized_export = _strip_secrets(exp_data)
    export_dir = repo_root / "keycloak"
    export_dir.mkdir(parents=True, exist_ok=True)
    export_path = export_dir / "realm-forgesight-local.json"
    export_path.write_text(json.dumps(sanitized_export, indent=2) + "\n", encoding="utf-8")
    print(f"REALM_EXPORT_WRITTEN={export_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
