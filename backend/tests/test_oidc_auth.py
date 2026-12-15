"""Security and integration tests for Keycloak OIDC JWT, JWKS rotation, RBAC & tenant isolation."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm
from pydantic import SecretStr
from sqlalchemy import select

from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.models import AuditEvent, ExternalIdentity, Tenant, UserAccount


class EphemeralJWKSServer:
    """Real local HTTP JWKS server supporting asymmetric signing and key rotation."""

    def __init__(self) -> None:
        self._keys: dict[str, rsa.RSAPrivateKey] = {}
        self.add_key("kid-1")
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path == "/jwks":
                    jwks_list: list[dict[str, Any]] = []
                    for kid, priv in outer._keys.items():
                        jwk = json.loads(RSAAlgorithm.to_jwk(priv.public_key()))
                        jwk["kid"] = kid
                        jwk["use"] = "sig"
                        jwk["alg"] = "RS256"
                        jwks_list.append(jwk)
                    payload = json.dumps({"keys": jwks_list}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                self.send_response(404)
                self.end_headers()

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def add_key(self, kid: str) -> rsa.RSAPrivateKey:
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._keys[kid] = private_key
        return private_key

    def rotate_to(self, new_kid: str) -> rsa.RSAPrivateKey:
        self._keys.clear()
        return self.add_key(new_kid)

    def sign(
        self,
        claims: dict[str, Any],
        *,
        kid: str = "kid-1",
        private_key: rsa.RSAPrivateKey | None = None,
    ) -> str:
        key = private_key or self._keys[kid]
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})

    @property
    def jwks_url(self) -> str:
        addr = self._server.server_address
        host = addr[0].decode("ascii") if isinstance(addr[0], bytes) else addr[0]
        return f"http://{host}:{addr[1]}/jwks"

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@contextmanager
def _oidc_client(
    tmp_path: Path,
    jwks: EphemeralJWKSServer,
    *,
    auth_mode: str = "hybrid",
    rate_limit_max: int = 10,
) -> Iterator[tuple[TestClient, Any]]:
    settings = Settings(
        app_env="development",
        app_debug=False,
        app_api_key=SecretStr("test-oidc-secret-value-at-least-32-chars"),
        tenant_id="default",
        database_url=f"sqlite:///{tmp_path / 'oidc.db'}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "missing-model.npz",
        auto_create_schema=True,
        auth_mode=auth_mode,  # type: ignore[arg-type]
        keycloak_issuer_url="http://127.0.0.1:8180/realms/forgesight",
        keycloak_audience="forgesight-backend",
        keycloak_jwks_url=jwks.jwks_url,
        keycloak_client_id="forgesight-frontend",
        auth_rate_limit_max_attempts=rate_limit_max,
        auth_rate_limit_window_seconds=300,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client, app


@pytest.fixture
def jwks_server() -> Iterator[EphemeralJWKSServer]:
    srv = EphemeralJWKSServer()
    srv.start()
    try:
        yield srv
    finally:
        srv.close()


def _base_claims(**overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": "http://127.0.0.1:8180/realms/forgesight",
        "aud": "forgesight-backend",
        "sub": f"kc-sub-{uuid4()}",
        "email": "qe.alice@forgesight.local",
        "email_verified": True,
        "preferred_username": "qe.alice@forgesight.local",
        "name": "Alice Engineer",
        "realm_access": {"roles": ["quality_engineer"]},
        "jti": str(uuid4()),
        "iat": now,
        "exp": now + 300,
    }
    claims.update(overrides)
    return claims


def test_valid_jwt_jit_provision_and_rbac_flow(
    tmp_path: Path, jwks_server: EphemeralJWKSServer
) -> None:
    token = jwks_server.sign(_base_claims())
    with _oidc_client(tmp_path, jwks_server, auth_mode="hybrid") as (client, app):
        resp = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["actor"] == "qe.alice@forgesight.local"
        assert body["tenant_id"] == "default"
        assert body["roles"] == ["quality_engineer"]
        assert "reviews:write" in body["permissions"]
        assert "users:manage" not in body["permissions"]

        # Verify ExternalIdentity + auth.oidc.provisioned persisted cleanly
        with app.state.session_factory() as db:
            ext = db.scalar(select(ExternalIdentity))
            assert ext is not None
            assert ext.email_at_link == "qe.alice@forgesight.local"
            audit = db.scalar(
                select(AuditEvent).where(AuditEvent.action == "auth.oidc.provisioned")
            )
            assert audit is not None

        # Verify RBAC enforcement rejects unauthorized user management
        users_resp = client.get("/api/v1/users", headers={"Authorization": f"Bearer {token}"})
        assert users_resp.status_code == 403


def test_oidc_session_exchange_sets_httponly_cookie_and_revokes_on_logout(
    tmp_path: Path, jwks_server: EphemeralJWKSServer
) -> None:
    jti = str(uuid4())
    token = jwks_server.sign(_base_claims(jti=jti, realm_access={"roles": ["plant_manager"]}))
    with _oidc_client(tmp_path, jwks_server, auth_mode="keycloak") as (client, app):
        cfg = client.get("/api/v1/auth/oidc/config")
        assert cfg.status_code == 200
        assert cfg.json()["oidc_enabled"] is True

        # Local login is blocked when AUTH_MODE=keycloak
        local_attempt = client.post(
            "/api/v1/auth/login",
            json={"api_key": "test-oidc-secret-value-at-least-32-chars"},
        )
        assert local_attempt.status_code == 403

        # Exchange Bearer token for HttpOnly cookie session
        exch = client.post(
            "/api/v1/auth/oidc/session", headers={"Authorization": f"Bearer {token}"}
        )
        assert exch.status_code == 200
        assert exch.json()["status"] == "authenticated"
        assert exch.json()["roles"] == ["plant_manager"]

        session_resp = client.get("/api/v1/auth/session")
        assert session_resp.status_code == 200
        assert session_resp.json()["actor"] == "qe.alice@forgesight.local"

        csrf = client.cookies.get("forgesight_csrf") or ""
        logout_resp = client.post("/api/v1/auth/logout", headers={"X-ForgeSight-CSRF": csrf})
        assert logout_resp.status_code == 200

        # Revoked cookie AND revoked OIDC JWT jti are both denied cleanly
        after_cookie = client.get("/api/v1/auth/session")
        assert after_cookie.status_code == 401

        with app.state.session_factory() as db:
            login_audit = db.scalar(
                select(AuditEvent).where(AuditEvent.action == "auth.oidc.login")
            )
            assert login_audit is not None


def test_invalid_signature_expired_issuer_audience_and_alg_rejected(
    tmp_path: Path, jwks_server: EphemeralJWKSServer
) -> None:
    rogue_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    bad_sig = jwks_server.sign(_base_claims(), private_key=rogue_key)
    expired = jwks_server.sign(_base_claims(exp=int(time.time()) - 120))
    wrong_iss = jwks_server.sign(_base_claims(iss="http://evil.local/realms/forgesight"))
    wrong_aud = jwks_server.sign(_base_claims(aud="other-app"))
    alg_none = jwt.encode(_base_claims(), key=None, algorithm="none")  # type: ignore[arg-type]

    with _oidc_client(tmp_path, jwks_server, auth_mode="hybrid") as (client, app):
        for token in (bad_sig, expired, wrong_iss, wrong_aud, alg_none):
            r = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {token}"})
            assert r.status_code == 401

        with app.state.session_factory() as db:
            fails = list(
                db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.oidc.failed"))
            )
            assert len(fails) == 5


def test_unverified_email_disabled_user_and_invalid_role_rejected(
    tmp_path: Path, jwks_server: EphemeralJWKSServer
) -> None:
    unverified = jwks_server.sign(_base_claims(email_verified=False))
    bad_role = jwks_server.sign(_base_claims(realm_access={"roles": ["unapproved_role"]}))
    sub = f"kc-disable-{uuid4()}"
    valid = jwks_server.sign(_base_claims(sub=sub, email="locked@forgesight.local"))

    with _oidc_client(tmp_path, jwks_server, auth_mode="hybrid") as (client, app):
        r1 = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {unverified}"})
        assert r1.status_code == 403

        r2 = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {bad_role}"})
        assert r2.status_code == 403

        # Provision valid user first, then disable in ForgeSight DB -> next request rejected 401
        ok_resp = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {valid}"})
        assert ok_resp.status_code == 200
        with app.state.session_factory.begin() as db:
            user = db.scalar(
                select(UserAccount).where(UserAccount.email == "locked@forgesight.local")
            )
            assert user is not None
            user.status = "disabled"

        r3 = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {valid}"})
        assert r3.status_code == 401


def test_cross_tenant_denial_and_dynamic_tenant_isolation(
    tmp_path: Path, jwks_server: EphemeralJWKSServer
) -> None:
    sub_a = f"kc-sub-a-{uuid4()}"
    sub_b = f"kc-sub-b-{uuid4()}"

    with _oidc_client(tmp_path, jwks_server, auth_mode="hybrid") as (client, app):
        with app.state.session_factory.begin() as db:
            db.add(Tenant(id="plant-a", name="Plant A", status="active"))
            db.add(Tenant(id="plant-b", name="Plant B", status="active"))

        tok_a = jwks_server.sign(
            _base_claims(
                sub=sub_a,
                email="a.eng@forgesight.local",
                preferred_username="a.eng@forgesight.local",
                tenant_id="plant-a",
                realm_access={"roles": ["factory_admin"]},
            )
        )
        tok_b = jwks_server.sign(
            _base_claims(
                sub=sub_b,
                email="b.eng@forgesight.local",
                preferred_username="b.eng@forgesight.local",
                tenant_id="plant-b",
                realm_access={"roles": ["factory_admin"]},
            )
        )
        # Create asset inside plant-a via user A
        create_a = client.post(
            "/api/v1/assets",
            json={"external_id": "LINE-A1", "name": "Plant A Line", "asset_type": "line"},
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert create_a.status_code == 201

        # User B strictly sees empty assets in plant-b and CANNOT delete LINE-A1
        list_b = client.get("/api/v1/assets", headers={"Authorization": f"Bearer {tok_b}"})
        assert list_b.status_code == 200
        assert list_b.json() == []
        del_b = client.delete(
            "/api/v1/assets/LINE-A1", headers={"Authorization": f"Bearer {tok_b}"}
        )
        assert del_b.status_code == 404

        # Token bound to plant-a trying to impersonate plant-b is rejected + audited
        spoof = jwks_server.sign(
            _base_claims(
                sub=sub_a,
                email="a.eng@forgesight.local",
                preferred_username="a.eng@forgesight.local",
                tenant_id="plant-b",
                realm_access={"roles": ["factory_admin"]},
            )
        )
        spoof_resp = client.get("/api/v1/assets", headers={"Authorization": f"Bearer {spoof}"})
        assert spoof_resp.status_code == 403

        # Unknown unprovisioned tenant rejected + audited
        unknown_tenant = jwks_server.sign(_base_claims(tenant_id="unknown-plant"))
        unk_resp = client.get(
            "/api/v1/assets", headers={"Authorization": f"Bearer {unknown_tenant}"}
        )
        assert unk_resp.status_code == 403

        with app.state.session_factory() as db:
            denied = list(
                db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.oidc.tenant_denied"))
            )
            assert len(denied) == 2


def test_revoked_bearer_jti_jwks_rotation_and_rate_limiting(
    tmp_path: Path, jwks_server: EphemeralJWKSServer
) -> None:
    jti = str(uuid4())
    tok1 = jwks_server.sign(_base_claims(jti=jti), kid="kid-1")

    with _oidc_client(tmp_path, jwks_server, auth_mode="hybrid", rate_limit_max=2) as (
        client,
        _app,
    ):
        s1 = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {tok1}"})
        assert s1.status_code == 200

        # Logout via Bearer token revokes the JTI
        logout = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {tok1}"})
        assert logout.status_code == 200
        after_revoke = client.get(
            "/api/v1/auth/session", headers={"Authorization": f"Bearer {tok1}"}
        )
        assert after_revoke.status_code == 401

        # Rotate JWKS to kid-2 and verify automatic refresh accepts kid-2 token
        jwks_server.rotate_to("kid-2")
        tok2 = jwks_server.sign(_base_claims(), kid="kid-2")
        s2 = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {tok2}"})
        assert s2.status_code == 200

        # Rate limiter triggers 429 after max_attempts failed Bearer tokens
        bad = "not-a-jwt"
        assert (
            client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {bad}"})
            .status_code
            == 401
        )
        assert (
            client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {bad}"})
            .status_code
            == 401
        )
        blocked = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {bad}"})
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers


def test_local_mode_blocks_oidc_and_preserves_local_login(
    tmp_path: Path, jwks_server: EphemeralJWKSServer
) -> None:
    tok = jwks_server.sign(_base_claims())
    with _oidc_client(tmp_path, jwks_server, auth_mode="local") as (client, _app):
        assert client.get("/api/v1/auth/oidc/config").json()["oidc_enabled"] is False
        assert (
            client.post("/api/v1/auth/oidc/session", headers={"Authorization": f"Bearer {tok}"})
            .status_code
            == 403
        )
        assert (
            client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {tok}"})
            .status_code
            == 401
        )
        local_login = client.post(
            "/api/v1/auth/login",
            json={"api_key": "test-oidc-secret-value-at-least-32-chars"},
        )
        assert local_login.status_code == 200


def test_platform_admin_role_mapping_permissions_and_tenant_admin_isolation(
    tmp_path: Path, jwks_server: EphemeralJWKSServer
) -> None:
    platform_sub = "kc-platform-admin-001"
    platform_claims = _base_claims(
        sub=platform_sub,
        email="saravananmk010@gmail.com",
        preferred_username="saravananmk010@gmail.com",
        name="Saravanan M K (Platform Admin)",
        tenant_id="default",
        realm_access={"roles": ["platform-admin"]},
    )
    platform_tok = jwks_server.sign(platform_claims)
    tenant_admin_tok = jwks_server.sign(
        _base_claims(
            sub="kc-tenant-admin-001",
            email="plant.admin@forgesight.local",
            preferred_username="plant.admin@forgesight.local",
            tenant_id="default",
            realm_access={"roles": ["factory_admin"]},
        )
    )
    regular_user_tok = jwks_server.sign(
        _base_claims(
            sub="kc-operator-001",
            email="op.line1@forgesight.local",
            preferred_username="op.line1@forgesight.local",
            tenant_id="default",
            realm_access={"roles": ["operator"]},
        )
    )

    with _oidc_client(tmp_path, jwks_server, auth_mode="hybrid") as (client, app):
        # 1. Authenticate Platform Admin via OIDC -> maps platform-admin -> platform_super_admin
        sess1 = client.get(
            "/api/v1/auth/session", headers={"Authorization": f"Bearer {platform_tok}"}
        )
        assert sess1.status_code == 200
        body = sess1.json()
        assert body["actor"] == "saravananmk010@gmail.com"
        assert body["roles"] == ["platform_super_admin"]
        assert "tenants:manage" in body["permissions"]
        assert "users:manage" in body["permissions"]

        # Repeat login reuses same UserAccount and ExternalIdentity without duplicates
        sess2 = client.get(
            "/api/v1/auth/session", headers={"Authorization": f"Bearer {platform_tok}"}
        )
        assert sess2.status_code == 200
        with app.state.session_factory() as db:
            users = list(
                db.scalars(
                    select(UserAccount).where(UserAccount.email == "saravananmk010@gmail.com")
                )
            )
            exts = list(
                db.scalars(
                    select(ExternalIdentity).where(ExternalIdentity.subject == platform_sub)
                )
            )
            assert len(users) == 1
            assert len(exts) == 1
            assert exts[0].user_id == users[0].id
            platform_user_id = users[0].id

        # 2. Platform Admin creates a tenant across the platform and audit event is persisted
        create_tenant = client.post(
            "/api/v1/tenants",
            json={"id": "plant-gamma", "name": "Plant Gamma"},
            headers={"Authorization": f"Bearer {platform_tok}"},
        )
        assert create_tenant.status_code == 201
        tenants_list = client.get(
            "/api/v1/tenants", headers={"Authorization": f"Bearer {platform_tok}"}
        )
        assert tenants_list.status_code == 200
        assert any(row["id"] == "plant-gamma" for row in tenants_list.json())

        # 3. Tenant Admin (factory_admin) cannot access Platform Admin endpoints or tamper with PA
        assert (
            client.get(
                "/api/v1/tenants", headers={"Authorization": f"Bearer {tenant_admin_tok}"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/tenants",
                json={"id": "rogue-tenant", "name": "Rogue"},
                headers={"Authorization": f"Bearer {tenant_admin_tok}"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/users",
                json={
                    "username": "escalate.me",
                    "email": "escalate@forgesight.local",
                    "display_name": "Escalate",
                    "password": "StrongPassword123!",
                    "roles": ["platform_super_admin"],
                },
                headers={"Authorization": f"Bearer {tenant_admin_tok}"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/users/{platform_user_id}/status",
                json={"status": "disabled", "reason": "Unauthorized escalation test"},
                headers={"Authorization": f"Bearer {tenant_admin_tok}"},
            ).status_code
            == 403
        )

        # 4. Regular user (operator) is rejected from both tenant admin & platform admin endpoints
        for endpoint in ("/api/v1/tenants", "/api/v1/users", "/api/v1/audit-events"):
            assert (
                client.get(endpoint, headers={"Authorization": f"Bearer {regular_user_tok}"})
                .status_code
                == 403
            )

        with app.state.session_factory() as db:
            tenant_audit = db.scalar(
                select(AuditEvent).where(
                    AuditEvent.action == "tenant.created",
                    AuditEvent.target_id == "plant-gamma",
                )
            )
            assert tenant_audit is not None
            assert tenant_audit.actor == "saravananmk010@gmail.com"
