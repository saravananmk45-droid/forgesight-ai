"""Comprehensive security & integration tests for Email OTP, /admin, and OTP config."""

from __future__ import annotations

import hmac
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select

from forgesight import security
from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.models import AuditEvent, OtpChallenge, OtpLockout
from forgesight.rbac import ensure_tenant_and_rbac

TEST_API_KEY = "otp-test-secret-0123456789abcdef0123456789"
TEST_CLIENT_SECRET = "test-backend-spi-secret-value-12345"


class FakeKeycloakSpiServer:
    """Local HTTP test double mimicking ForgeSight's Keycloak verify-credentials SPI."""

    def __init__(self) -> None:
        self.users: dict[str, dict[str, Any]] = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                if self.path != "/realms/forgesight/forgesight-auth/verify-credentials":
                    self.send_response(404)
                    self.end_headers()
                    return
                cid = self.headers.get("X-ForgeSight-Client-Id", "")
                csec = self.headers.get("X-ForgeSight-Client-Secret", "")
                if cid != "forgesight-backend" or not hmac.compare_digest(csec, TEST_CLIENT_SECRET):
                    self._json(401, {"error": "unauthorized_client", "detail": "Invalid client"})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                email = str(body.get("email", "")).strip().lower()
                password = str(body.get("password", ""))
                record = outer.users.get(email)
                if record is None or record["password"] != password:
                    self._json(
                        401,
                        {"error": "invalid_credentials", "detail": "Invalid email or password"},
                    )
                    return
                if not record.get("email_verified", True):
                    self._json(
                        403,
                        {
                            "error": "email_not_verified",
                            "detail": "Verified email address is required",
                        },
                    )
                    return
                self._json(
                    200,
                    {
                        "sub": record["sub"],
                        "username": email,
                        "email": email,
                        "email_verified": True,
                        "display_name": record["display_name"],
                        "tenant_id": record.get("tenant_id", "test-tenant"),
                        "roles": record["roles"],
                    },
                )

            def _json(self, code: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def issuer_url(self) -> str:
        addr = self._server.server_address
        host = addr[0].decode("ascii") if isinstance(addr[0], bytes) else addr[0]
        return f"http://{host}:{addr[1]}/realms/forgesight"

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@contextmanager
def _otp_test_client(
    tmp_path: Path,
    *,
    auth_mode: str = "hybrid",
) -> Iterator[tuple[TestClient, Any, FakeKeycloakSpiServer, list[dict[str, Any]]]]:
    spi = FakeKeycloakSpiServer()
    spi.users["operator@plant.local"] = {
        "sub": "kc-op-1",
        "password": "OperatorPassword123!",
        "display_name": "Line Operator",
        "roles": ["operator"],
    }
    spi.users["superadmin@plant.local"] = {
        "sub": "kc-pa-1",
        "password": "SuperAdminPassword123!",
        "display_name": "Platform Super Admin",
        "roles": ["platform-admin"],
    }
    spi.start()

    sent_emails: list[dict[str, Any]] = []

    def capture_sender(to_email: str, otp_code: str, expiry_seconds: int, scope: str) -> None:
        sent_emails.append(
            {
                "to": to_email,
                "otp": otp_code,
                "expiry_seconds": expiry_seconds,
                "scope": scope,
            }
        )

    settings = Settings(
        app_api_key=SecretStr(TEST_API_KEY),
        tenant_id="test-tenant",
        database_url=f"sqlite:///{(tmp_path / 'otp.sqlite3').as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "models" / "current.npz",
        auto_create_schema=True,
        allowed_origins="http://testserver",
        auth_mode=auth_mode,  # type: ignore[arg-type]
        keycloak_issuer_url=spi.issuer_url,
        keycloak_client_id="forgesight-frontend",
        keycloak_backend_client_id="forgesight-backend",
        keycloak_client_secret=TEST_CLIENT_SECRET,  # type: ignore[arg-type]
    )
    app = create_app(settings)
    app.state.otp_sender = capture_sender
    try:
        with TestClient(app) as client:
            yield client, app, spi, sent_emails
    finally:
        spi.close()


def test_normal_user_email_otp_flow_and_no_plaintext_storage(tmp_path: Path) -> None:
    with _otp_test_client(tmp_path) as (client, app, _spi, sent_emails):
        # Step 1: Legacy password/API-key bypass is blocked in hybrid mode
        bypass = client.post("/api/v1/auth/login", json={"api_key": TEST_API_KEY})
        assert bypass.status_code == 403

        # Step 2: Invalid password returns 401 and sends zero OTPs
        bad = client.post(
            "/api/v1/auth/login/start",
            json={"email": "operator@plant.local", "password": "wrong", "scope": "workspace"},
        )
        assert bad.status_code == 401
        assert len(sent_emails) == 0

        # Step 3: Valid Keycloak credentials initiate Email OTP without issuing cookies yet
        start = client.post(
            "/api/v1/auth/login/start",
            json={
                "email": "operator@plant.local",
                "password": "OperatorPassword123!",
                "scope": "workspace",
            },
        )
        assert start.status_code == 200
        start_body = start.json()
        assert start_body["status"] == "otp_required"
        assert start_body["expires_in_seconds"] == 300
        assert start_body["resend_cooldown_seconds"] == 60
        assert start_body["max_attempts"] == 3
        assert security.COOKIE_NAME not in client.cookies
        assert len(sent_emails) == 1
        otp_code = sent_emails[0]["otp"]
        assert otp_code not in start.text

        # Confirm session cannot be accessed before OTP verification
        assert client.get("/api/v1/auth/session").status_code == 401

        # Verify DB stores only HMAC digest (not plaintext OTP)
        with app.state.session_factory() as db:
            row = db.get(OtpChallenge, start_body["challenge_id"])
            assert row is not None
            assert otp_code not in row.otp_hash
            assert len(row.otp_hash) == 64

        # Cross-scope hijack (/admin) using workspace challenge must fail
        cross_scope = client.post(
            "/api/v1/auth/login/verify-otp",
            json={
                "challenge_id": start_body["challenge_id"],
                "otp_code": otp_code,
                "scope": "admin",
            },
        )
        assert cross_scope.status_code == 401

        # Step 4: Verify OTP in workspace scope -> issues session cookies
        verify = client.post(
            "/api/v1/auth/login/verify-otp",
            json={
                "challenge_id": start_body["challenge_id"],
                "otp_code": otp_code,
                "scope": "workspace",
            },
        )
        assert verify.status_code == 200
        assert verify.json()["roles"] == ["machine_operator"]
        assert security.COOKIE_NAME in client.cookies

        # Replay of consumed OTP must be rejected
        replay = client.post(
            "/api/v1/auth/login/verify-otp",
            json={
                "challenge_id": start_body["challenge_id"],
                "otp_code": otp_code,
                "scope": "workspace",
            },
        )
        assert replay.status_code == 401

        # Normal user CANNOT access Super Admin OTP configuration APIs
        assert client.get("/api/v1/auth/otp-config").status_code == 403


def test_resend_cooldown_previous_invalidation_expiry_and_lockout_lifecycle(
    tmp_path: Path,
) -> None:
    with _otp_test_client(tmp_path) as (client, app, _spi, sent_emails):
        s1 = client.post(
            "/api/v1/auth/login/start",
            json={
                "email": "operator@plant.local",
                "password": "OperatorPassword123!",
                "scope": "workspace",
            },
        ).json()
        first_otp = sent_emails[0]["otp"]

        # Immediate resend blocked by 1-minute cooldown
        too_soon = client.post(
            "/api/v1/auth/login/resend-otp",
            json={"challenge_id": s1["challenge_id"], "scope": "workspace"},
        )
        assert too_soon.status_code == 429

        # Advance resend_available_at in DB to simulate cooldown elapsing
        with app.state.session_factory.begin() as db:
            row = db.get(OtpChallenge, s1["challenge_id"])
            assert row is not None
            row.resend_available_at = datetime.now(UTC) - timedelta(seconds=1)

        s2 = client.post(
            "/api/v1/auth/login/resend-otp",
            json={"challenge_id": s1["challenge_id"], "scope": "workspace"},
        )
        assert s2.status_code == 200
        new_challenge = s2.json()["challenge_id"]
        second_otp = sent_emails[1]["otp"]

        # Previous OTP challenge must now be invalidated
        old_attempt = client.post(
            "/api/v1/auth/login/verify-otp",
            json={"challenge_id": s1["challenge_id"], "otp_code": first_otp, "scope": "workspace"},
        )
        assert old_attempt.status_code == 401

        # 3 incorrect OTP attempts lock the account (default max_attempts = 3)
        wrong_otp = "000000" if second_otp != "000000" else "999999"
        for expected_code in (401, 401, 423):
            res = client.post(
                "/api/v1/auth/login/verify-otp",
                json={"challenge_id": new_challenge, "otp_code": wrong_otp, "scope": "workspace"},
            )
            assert res.status_code == expected_code

        # Locked account cannot start a new login until lockout duration expires
        blocked_start = client.post(
            "/api/v1/auth/login/start",
            json={
                "email": "operator@plant.local",
                "password": "OperatorPassword123!",
                "scope": "workspace",
            },
        )
        assert blocked_start.status_code == 423

        # Simulate lockout expiry -> automatic restoration without admin intervention
        with app.state.session_factory.begin() as db:
            lock = db.get(OtpLockout, "operator@plant.local")
            assert lock is not None
            lock.locked_until = datetime.now(UTC) - timedelta(seconds=1)

        restored = client.post(
            "/api/v1/auth/login/start",
            json={
                "email": "operator@plant.local",
                "password": "OperatorPassword123!",
                "scope": "workspace",
            },
        )
        assert restored.status_code == 200

        # Simulate expiry of the restored challenge
        restored_id = restored.json()["challenge_id"]
        with app.state.session_factory.begin() as db:
            ch = db.get(OtpChallenge, restored_id)
            assert ch is not None
            ch.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        expired_resp = client.post(
            "/api/v1/auth/login/verify-otp",
            json={
                "challenge_id": restored_id,
                "otp_code": sent_emails[2]["otp"],
                "scope": "workspace",
            },
        )
        assert expired_resp.status_code == 401


def test_admin_route_super_admin_otp_config_and_role_sync(tmp_path: Path) -> None:
    with _otp_test_client(tmp_path) as (client, app, spi, sent_emails):
        # Normal operator MUST be denied at /admin login start and logged in audit
        denied_admin = client.post(
            "/api/v1/auth/login/start",
            json={
                "email": "operator@plant.local",
                "password": "OperatorPassword123!",
                "scope": "admin",
            },
        )
        assert denied_admin.status_code == 403
        with app.state.session_factory() as db:
            denied_ev = db.scalar(
                select(AuditEvent).where(AuditEvent.action == "auth.admin.denied")
            )
            assert denied_ev is not None

        # Super Admin logs in via /admin (platform-admin role in Keycloak)
        sa_start = client.post(
            "/api/v1/auth/login/start",
            json={
                "email": "superadmin@plant.local",
                "password": "SuperAdminPassword123!",
                "scope": "admin",
            },
        )
        assert sa_start.status_code == 200
        sa_verify = client.post(
            "/api/v1/auth/login/verify-otp",
            json={
                "challenge_id": sa_start.json()["challenge_id"],
                "otp_code": sent_emails[-1]["otp"],
                "scope": "admin",
            },
        )
        assert sa_verify.status_code == 200
        assert sa_verify.json()["roles"] == ["platform_super_admin"]

        client.headers[security.CSRF_HEADER_NAME] = (
            client.cookies.get(security.CSRF_COOKIE_NAME) or ""
        )
        policy = client.get("/api/v1/auth/otp-config")
        assert policy.status_code == 200
        assert policy.json()["config"]["otp_expiry_seconds"] == 300
        assert policy.json()["config"]["resend_cooldown_seconds"] == 60
        assert policy.json()["config"]["max_verification_attempts"] == 3
        assert policy.json()["config"]["lockout_duration_seconds"] == 600

        # Update dynamic OTP settings: 3 min expiry, 30s cooldown, 5 attempts, 1 day lockout
        updated = client.put(
            "/api/v1/auth/otp-config",
            json={
                "otp_expiry_seconds": 180,
                "resend_cooldown_seconds": 30,
                "max_verification_attempts": 5,
                "lockout_duration_seconds": 86400,
                "auto_unlock_enabled": True,
            },
        )
        assert updated.status_code == 200
        assert updated.json()["config"]["otp_expiry_seconds"] == 180
        assert updated.json()["config"]["lockout_duration_seconds"] == 86400

        # Next user challenge reflects new dynamic settings immediately
        client.post("/api/v1/auth/logout")
        client.headers.pop(security.CSRF_HEADER_NAME, None)

        # Simulate role promotion in Keycloak (operator -> quality_engineer)
        spi.users["operator@plant.local"]["roles"] = ["quality_engineer"]
        op_start = client.post(
            "/api/v1/auth/login/start",
            json={
                "email": "operator@plant.local",
                "password": "OperatorPassword123!",
                "scope": "workspace",
            },
        )
        assert op_start.status_code == 200
        assert op_start.json()["expires_in_seconds"] == 180
        assert op_start.json()["resend_cooldown_seconds"] == 30
        assert op_start.json()["max_attempts"] == 5

        op_verify = client.post(
            "/api/v1/auth/login/verify-otp",
            json={
                "challenge_id": op_start.json()["challenge_id"],
                "otp_code": sent_emails[-1]["otp"],
                "scope": "workspace",
            },
        )
        assert op_verify.status_code == 200
        assert op_verify.json()["roles"] == ["quality_engineer"]


def _tiny_png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (32, 24), (80, 120, 140)).save(buf, format="PNG")
    return buf.getvalue()


def _unified_otp_login(
    client: TestClient,
    sent_emails: list[dict[str, Any]],
    *,
    email: str,
    password: str,
) -> dict[str, Any]:
    start = client.post(
        "/api/v1/auth/login/start",
        json={"email": email, "password": password, "scope": "unified"},
    )
    assert start.status_code == 200, start.text
    verify = client.post(
        "/api/v1/auth/login/verify-otp",
        json={
            "challenge_id": start.json()["challenge_id"],
            "otp_code": sent_emails[-1]["otp"],
            "scope": "unified",
        },
    )
    assert verify.status_code == 200, verify.text
    client.headers[security.CSRF_HEADER_NAME] = (
        client.cookies.get(security.CSRF_COOKIE_NAME) or ""
    )
    return dict(verify.json())


def test_unified_login_same_role_account_isolation_and_super_admin_global_dashboard(
    tmp_path: Path,
) -> None:
    with _otp_test_client(tmp_path) as (client, app, spi, sent_emails):
        spi.users["op.a@plant.local"] = {
            "sub": "kc-op-a",
            "password": "OperatorPasswordA123!",
            "display_name": "Operator Account A",
            "tenant_id": "test-tenant",
            "roles": ["machine_operator"],
        }
        spi.users["op.b@plant.local"] = {
            "sub": "kc-op-b",
            "password": "OperatorPasswordB123!",
            "display_name": "Operator Account B",
            "tenant_id": "test-tenant",
            "roles": ["machine_operator"],
        }
        spi.users["fa.gamma@plant.local"] = {
            "sub": "kc-fa-gamma",
            "password": "FactoryAdminGamma123!",
            "display_name": "Factory Admin Gamma",
            "tenant_id": "tenant-gamma",
            "roles": ["plant_admin"],
        }

        with app.state.session_factory.begin() as db:
            ensure_tenant_and_rbac(db, "test-tenant")
            ensure_tenant_and_rbac(db, "tenant-gamma", "Plant Gamma")

        # 1. Unified Super Admin login & workstation setup via factory_admin in test-tenant
        sa_info = _unified_otp_login(
            client,
            sent_emails,
            email="superadmin@plant.local",
            password="SuperAdminPassword123!",
        )
        assert sa_info["roles"] == ["platform_super_admin"]
        assert client.get("/api/v1/admin/overview").status_code == 200

        # Seed a plant asset in test-tenant as factory_admin
        client.post("/api/v1/auth/logout")
        client.cookies.clear()
        client.headers.pop(security.CSRF_HEADER_NAME, None)
        spi.users["fa.test@plant.local"] = {
            "sub": "kc-fa-test",
            "password": "FactoryAdminTest123!",
            "display_name": "Factory Admin Test",
            "tenant_id": "test-tenant",
            "roles": ["plant_admin"],
        }
        _unified_otp_login(
            client,
            sent_emails,
            email="fa.test@plant.local",
            password="FactoryAdminTest123!",
        )
        # Normal factory_admin MUST NOT access global /admin endpoints
        assert client.get("/api/v1/admin/overview").status_code == 403
        assert client.get("/api/v1/admin/users").status_code == 403
        assert client.get("/api/v1/admin/tenants/test-tenant/summary").status_code == 403

        assert (
            client.post(
                "/api/v1/assets",
                json={"external_id": "WS-ISO-1", "name": "Isolated Station 1"},
            ).status_code
            == 201
        )

        # 2. Account A (operator) uploads an inspection
        with TestClient(app) as client_a, TestClient(app) as client_b:
            _unified_otp_login(
                client_a,
                sent_emails,
                email="op.a@plant.local",
                password="OperatorPasswordA123!",
            )
            insp_a = client_a.post(
                "/api/v1/inspections",
                data={
                    "asset_external_id": "WS-ISO-1",
                    "source_id": "OBS-A-001",
                    "product_code": "PN-A",
                    "batch_id": "LOT-A",
                },
                files={"image": ("a.png", _tiny_png(), "image/png")},
            )
            assert insp_a.status_code == 201
            insp_a_id = insp_a.json()["id"]
            assert client_a.get("/api/v1/inspections/summary").json()["total"] == 1
            assert len(client_a.get("/api/v1/inspections").json()) == 1

            # 3. Account B (same role `operator`, same tenant `test-tenant`)
            #    MUST NOT see Account A's data
            _unified_otp_login(
                client_b,
                sent_emails,
                email="op.b@plant.local",
                password="OperatorPasswordB123!",
            )
            assert client_b.get("/api/v1/inspections").json() == []
            assert client_b.get("/api/v1/inspections/summary").json()["total"] == 0
            assert client_b.get(f"/api/v1/inspections/{insp_a_id}").status_code == 404
            assert client_b.get(f"/api/v1/inspections/{insp_a_id}/image").status_code == 404
            assert (
                client_b.post(
                    f"/api/v1/inspections/{insp_a_id}/reviews",
                    json={"disposition": "confirmed_defect", "reason": "IDOR attempt"},
                ).status_code
                in {403, 404}
            )
            assert client_b.get("/api/v1/admin/overview").status_code == 403

        # 4. Separate tenant factory_admin (tenant-gamma) cannot see test-tenant assets/inspections
        with TestClient(app) as client_gamma:
            _unified_otp_login(
                client_gamma,
                sent_emails,
                email="fa.gamma@plant.local",
                password="FactoryAdminGamma123!",
            )
            assert client_gamma.get("/api/v1/assets").json() == []
            assert client_gamma.get("/api/v1/inspections").json() == []
            assert client_gamma.get("/api/v1/admin/overview").status_code == 403

        # 5. Super Admin Global Platform Dashboard shows cross-tenant stats & audited drill-down
        with TestClient(app) as client_sa:
            _unified_otp_login(
                client_sa,
                sent_emails,
                email="superadmin@plant.local",
                password="SuperAdminPassword123!",
            )
            ov = client_sa.get("/api/v1/admin/overview")
            assert ov.status_code == 200
            ov_body = ov.json()
            assert ov_body["total_tenants"] >= 2
            assert ov_body["total_users"] >= 4
            assert ov_body["total_inspections"] == 1
            tenant_ids = {t["tenant_id"] for t in ov_body["tenant_summaries"]}
            assert {"test-tenant", "tenant-gamma"} <= tenant_ids

            drill = client_sa.get("/api/v1/admin/tenants/test-tenant/summary")
            assert drill.status_code == 200
            drill_body = drill.json()
            assert drill_body["summary"]["tenant_id"] == "test-tenant"
            assert drill_body["summary"]["inspection_count"] == 1
            assert any(u["email"] == "op.a@plant.local" for u in drill_body["users"])
            assert client_sa.get("/api/v1/admin/tenants/missing/summary").status_code == 404

            with app.state.session_factory() as db:
                drill_audit = db.scalar(
                    select(AuditEvent).where(
                        AuditEvent.action == "admin.tenant_summary.viewed",
                        AuditEvent.target_id == "test-tenant",
                    )
                )
                assert drill_audit is not None
