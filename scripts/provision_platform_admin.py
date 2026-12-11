"""Provision and link the ForgeSight AI Platform Admin in Keycloak and PostgreSQL.

Reads Keycloak bootstrap admin credentials strictly from `.env.keycloak.local` / environment
and requests the temporary Platform Admin password via `FORGESIGHT_PLATFORM_ADMIN_PASSWORD` or an
interactive terminal prompt (`getpass`). Never hardcodes, stores, or logs passwords or secrets.
"""

from __future__ import annotations

import getpass
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from forgesight.db import normalize_database_url
from forgesight.models import (
    AuditEvent,
    ExternalIdentity,
    Role,
    UserAccount,
    UserRoleAssignment,
)
from forgesight.rbac import ensure_tenant_and_rbac
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, joinedload, sessionmaker

KC_BASE = os.environ.get("KEYCLOAK_BASE_URL", "http://127.0.0.1:8180").rstrip("/")
REALM_NAME = os.environ.get("KEYCLOAK_REALM", "forgesight")
ISSUER_URL = f"{KC_BASE}/realms/{REALM_NAME}"
KEYCLOAK_PLATFORM_ROLE = "platform-admin"
FORGESIGHT_PLATFORM_ROLE = "platform_super_admin"
DEFAULT_ADMIN_EMAIL = "saravananmk010@gmail.com"
DEFAULT_DISPLAY_NAME = "Saravanan M K (Platform Admin)"
DEFAULT_TENANT_ID = os.environ.get("TENANT_ID", "local-development")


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
        return exc.code, exc.read().decode("utf-8", errors="replace")


def _ensure_keycloak_platform_admin(
    admin_token: str,
    *,
    email: str,
    password: str,
    tenant_id: str,
    require_password_update: bool,
) -> str:
    # 1. Ensure dedicated `platform-admin` realm role exists
    r_status, role_obj = _http_json(
        "GET",
        f"{KC_BASE}/admin/realms/{REALM_NAME}/roles/{KEYCLOAK_PLATFORM_ROLE}",
        token=admin_token,
    )
    if r_status == 404:
        c_status, c_body = _http_json(
            "POST",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/roles",
            token=admin_token,
            payload={
                "name": KEYCLOAK_PLATFORM_ROLE,
                "description": "Dedicated ForgeSight AI Platform Admin role across tenants",
            },
        )
        if c_status not in (200, 201, 204):
            raise RuntimeError(f"Failed creating {KEYCLOAK_PLATFORM_ROLE}: {c_status} {c_body}")
        r_status, role_obj = _http_json(
            "GET",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/roles/{KEYCLOAK_PLATFORM_ROLE}",
            token=admin_token,
        )
    if r_status != 200 or not isinstance(role_obj, dict):
        raise RuntimeError(f"Could not resolve {KEYCLOAK_PLATFORM_ROLE} role in Keycloak")

    # 2. Upsert Keycloak user with email-as-username and platform tenant attribute
    _, existing_users = _http_json(
        "GET",
        f"{KC_BASE}/admin/realms/{REALM_NAME}/users?email={urllib.parse.quote(email)}&exact=true",
        token=admin_token,
    )
    if isinstance(existing_users, list) and existing_users:
        kc_user_id = str(existing_users[0]["id"])
        user_payload = dict(existing_users[0])
        user_payload.update(
            {
                "username": email,
                "email": email,
                "firstName": "Saravanan",
                "lastName": "M K",
                "enabled": True,
                "emailVerified": True,
                "attributes": {"tenant_id": [tenant_id]},
            }
        )
        upd_status, upd_body = _http_json(
            "PUT",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/users/{kc_user_id}",
            token=admin_token,
            payload=user_payload,
        )
        if upd_status not in (200, 204):
            raise RuntimeError(f"Failed updating Platform Admin in Keycloak: {upd_status} {upd_body}")
        action_status = "KEYCLOAK_USER_UPDATED"
    else:
        required_actions = ["CONFIGURE_TOTP"]
        if require_password_update:
            required_actions.append("UPDATE_PASSWORD")
        create_payload: dict[str, Any] = {
            "username": email,
            "email": email,
            "firstName": "Saravanan",
            "lastName": "M K",
            "enabled": True,
            "emailVerified": True,
            "requiredActions": required_actions,
            "attributes": {"tenant_id": [tenant_id]},
        }
        cs, cb = _http_json(
            "POST",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/users",
            token=admin_token,
            payload=create_payload,
        )
        if cs not in (200, 201):
            raise RuntimeError(f"Failed creating Platform Admin in Keycloak: {cs} {cb}")
        _, existing_users = _http_json(
            "GET",
            f"{KC_BASE}/admin/realms/{REALM_NAME}/users?email={urllib.parse.quote(email)}&exact=true",
            token=admin_token,
        )
        assert isinstance(existing_users, list) and existing_users
        kc_user_id = str(existing_users[0]["id"])
        action_status = "KEYCLOAK_USER_CREATED"

    # 3. Set password via Reset Password API without ever printing credentials
    pw_status, pw_body = _http_json(
        "PUT",
        f"{KC_BASE}/admin/realms/{REALM_NAME}/users/{kc_user_id}/reset-password",
        token=admin_token,
        payload={"type": "password", "value": password, "temporary": require_password_update},
    )
    if pw_status not in (200, 204):
        raise RuntimeError(f"Failed setting Platform Admin password: {pw_status} {pw_body}")

    # 4. Assign ONLY `platform-admin` realm role (keep distinct from tenant/regular roles)
    _, current_roles = _http_json(
        "GET",
        f"{KC_BASE}/admin/realms/{REALM_NAME}/users/{kc_user_id}/role-mappings/realm",
        token=admin_token,
    )
    if isinstance(current_roles, list):
        remove_list = [
            r
            for r in current_roles
            if isinstance(r, dict)
            and r.get("name")
            in {
                "factory_admin",
                "plant_manager",
                "quality_engineer",
                "operator",
                "maintenance_engineer",
                "ai_ml_engineer",
                "auditor",
                "platform_super_admin",
            }
        ]
        if remove_list:
            _http_json(
                "DELETE",
                f"{KC_BASE}/admin/realms/{REALM_NAME}/users/{kc_user_id}/role-mappings/realm",
                token=admin_token,
                payload=remove_list,
            )

    assign_status, assign_body = _http_json(
        "POST",
        f"{KC_BASE}/admin/realms/{REALM_NAME}/users/{kc_user_id}/role-mappings/realm",
        token=admin_token,
        payload=[role_obj],
    )
    if assign_status not in (200, 204):
        raise RuntimeError(f"Failed assigning {KEYCLOAK_PLATFORM_ROLE}: {assign_status} {assign_body}")

    print(f"{action_status}={email}")
    print(f"KEYCLOAK_SUBJECT_ASSIGNED={kc_user_id}")
    print(f"KEYCLOAK_REALM_ROLE={KEYCLOAK_PLATFORM_ROLE}")
    return kc_user_id


def _link_external_identity_in_db(
    db_url: str,
    *,
    kc_subject: str,
    email: str,
    tenant_id: str,
) -> None:
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(normalize_database_url(db_url), connect_args=connect_args, pool_pre_ping=True)
    SessionLocal: sessionmaker[Session] = sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    try:
        with SessionLocal.begin() as session:
            ensure_tenant_and_rbac(session, tenant_id)
            session.flush()

            platform_role = session.scalar(
                select(Role).where(Role.name == FORGESIGHT_PLATFORM_ROLE)
            )
            if platform_role is None:
                raise RuntimeError(f"Missing RBAC role '{FORGESIGHT_PLATFORM_ROLE}' in database")

            existing_ext = session.scalar(
                select(ExternalIdentity)
                .options(
                    joinedload(ExternalIdentity.user)
                    .joinedload(UserAccount.role_assignments)
                    .joinedload(UserRoleAssignment.role)
                )
                .where(
                    ExternalIdentity.issuer == ISSUER_URL,
                    ExternalIdentity.subject == kc_subject,
                )
            )

            if existing_ext is not None:
                user = existing_ext.user
                if existing_ext.tenant_id != tenant_id:
                    raise RuntimeError(
                        "Existing ExternalIdentity is bound to a different tenant; refusing overwrite"
                    )
                user.email_verified = True
                user.status = "active"
                existing_ext.email_at_link = email
                db_action = "DB_EXTERNAL_IDENTITY_VERIFIED"
            else:
                existing_user = session.scalar(
                    select(UserAccount)
                    .options(
                        joinedload(UserAccount.role_assignments).joinedload(UserRoleAssignment.role)
                    )
                    .where(
                        UserAccount.tenant_id == tenant_id,
                        UserAccount.email == email,
                    )
                )
                if existing_user is None:
                    user = UserAccount(
                        tenant_id=tenant_id,
                        username=email,
                        email=email,
                        display_name=DEFAULT_DISPLAY_NAME,
                        email_verified=True,
                        password_hash="!keycloak-external-identity",
                        status="active",
                    )
                    session.add(user)
                    session.flush()
                    db_action = "DB_PLATFORM_ADMIN_CREATED"
                else:
                    user = existing_user
                    user.email_verified = True
                    user.status = "active"
                    db_action = "DB_PLATFORM_ADMIN_LINKED"

                session.add(
                    ExternalIdentity(
                        tenant_id=tenant_id,
                        user_id=user.id,
                        provider="keycloak",
                        issuer=ISSUER_URL,
                        subject=kc_subject,
                        email_at_link=email,
                    )
                )

            existing_assignment = session.scalar(
                select(UserRoleAssignment).where(
                    UserRoleAssignment.tenant_id == tenant_id,
                    UserRoleAssignment.user_id == user.id,
                    UserRoleAssignment.role_id == platform_role.id,
                )
            )
            if existing_assignment is None:
                session.add(
                    UserRoleAssignment(
                        tenant_id=tenant_id,
                        user_id=user.id,
                        role_id=platform_role.id,
                        assigned_by="keycloak-platform-admin-provision",
                    )
                )

            session.add(
                AuditEvent(
                    tenant_id=tenant_id,
                    actor="platform-admin-provision",
                    action="auth.oidc.platform_admin_provisioned",
                    target_id=user.id,
                )
            )
            print(f"{db_action}={user.id}")
            print(f"DB_MAPPED_ROLE={FORGESIGHT_PLATFORM_ROLE}")
            print(f"DB_TENANT_ID={tenant_id}")
    finally:
        engine.dispose()


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    kc_env = _load_env_file(repo_root / ".env.keycloak.local")
    admin_user = os.environ.get("KC_BOOTSTRAP_ADMIN_USERNAME") or kc_env.get(
        "KC_BOOTSTRAP_ADMIN_USERNAME", ""
    )
    admin_pass = os.environ.get("KC_BOOTSTRAP_ADMIN_PASSWORD") or kc_env.get(
        "KC_BOOTSTRAP_ADMIN_PASSWORD", ""
    )
    if not admin_user or not admin_pass:
        raise RuntimeError("Keycloak bootstrap admin credentials missing from .env.keycloak.local/env")

    load_dotenv(repo_root / ".env")
    load_dotenv(repo_root / ".env.local", override=True)
    db_url = os.environ.get("DATABASE_URL", "")
    if not db_url:
        raise RuntimeError("DATABASE_URL missing from .env / .env.local")

    email = os.environ.get("FORGESIGHT_PLATFORM_ADMIN_EMAIL", DEFAULT_ADMIN_EMAIL).strip().lower()
    password = os.environ.get("FORGESIGHT_PLATFORM_ADMIN_PASSWORD", "")
    if not password:
        if not sys.stdin.isatty():
            raise RuntimeError(
                "Set FORGESIGHT_PLATFORM_ADMIN_PASSWORD in process env or run interactively"
            )
        password = getpass.getpass(f"Enter initial temporary password for {email}: ")
    if len(password) < 12:
        raise RuntimeError("Platform Admin password must be at least 12 characters")

    require_pw_change = os.environ.get("FORGESIGHT_REQUIRE_PASSWORD_CHANGE", "false").lower() == "true"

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
        raise RuntimeError(f"Keycloak admin authentication failed with HTTP {status_code}")
    admin_token = str(token_data["access_token"])

    kc_subject = _ensure_keycloak_platform_admin(
        admin_token,
        email=email,
        password=password,
        tenant_id=DEFAULT_TENANT_ID,
        require_password_update=require_pw_change,
    )
    _link_external_identity_in_db(
        db_url,
        kc_subject=kc_subject,
        email=email,
        tenant_id=DEFAULT_TENANT_ID,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
