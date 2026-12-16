"""End-to-end tests for v2.1 Email + Password + OTP, onboarding, and Super Admin Keycloak sync."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from forgesight.services.email_templates import build_otp_email_bodies
from forgesight.services.keycloak_admin import (
    KeycloakSyncResult,
    _resolve_keycloak_admin_base,
    provision_keycloak_user,
)

TEST_KEY = "v21-test-only-secret-0123456789abcdef0123456"


@pytest.fixture()
def v21_client(
    tmp_path: Path,
) -> Iterator[tuple[TestClient, Any, list[dict[str, Any]], list[dict[str, Any]]]]:
    sent: list[dict[str, Any]] = []
    kc_syncs: list[dict[str, Any]] = []

    def capture_sender(to_email: str, otp_code: str, expiry_seconds: int, scope: str) -> None:
        sent.append(
            {
                "to": to_email,
                "otp": otp_code,
                "expiry_seconds": expiry_seconds,
                "scope": scope,
            }
        )

    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="v21-tenant",
        database_url=f"sqlite:///{(tmp_path / 'v21.sqlite3').as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "models" / "missing.npz",
        auto_create_schema=True,
        auth_mode="hybrid",
        keycloak_issuer_url="http://127.0.0.1:8180/realms/forgesight-prod",
        keycloak_client_id="forgesight-web",
        allowed_origins="http://testserver",
    )
    app = create_app(settings)
    app.state.otp_sender = capture_sender

    def fake_kc_sync(**kwargs: Any) -> KeycloakSyncResult:
        kc_syncs.append(kwargs)
        return KeycloakSyncResult(
            synced=True,
            keycloak_user_id=f"kc-uuid-{kwargs['username']}",
            status="synced",
            detail="Synced in test hook",
        )

    app.state.keycloak_admin_sync = fake_kc_sync
    with TestClient(app) as client:
        yield client, app, sent, kc_syncs


def test_email_template_contains_branded_header_and_metadata() -> None:
    subject, plain, html = build_otp_email_bodies(
        otp_code="482910",
        recipient_email="saravananmk010@gmail.com",
        expiry_minutes=5,
        request_ip="10.42.0.12",
    )
    assert subject == "Welcome to ForgeSight AI — Sign-In Verification Code"
    assert "482910" in plain
    assert "Welcome to ForgeSight AI — Sign-In Verification Code" in html
    assert "482910" in html
    assert "5 minute(s)" in html
    assert "10.42.0.12" in html


def test_seeded_super_admin_password_otp_welcome_and_admin_user_provisioning(
    v21_client: tuple[TestClient, Any, list[dict[str, Any]], list[dict[str, Any]]],
) -> None:
    client, _app, sent, kc_syncs = v21_client

    # Missing or wrong password / unprovisioned account returns 401 or 422
    missing_pw = client.post(
        "/api/v1/auth/login-otp/request",
        json={"email": "saravananmk010@gmail.com"},
    )
    assert missing_pw.status_code == 422

    unprov = client.post(
        "/api/v1/auth/login-otp/request",
        json={"email": "stranger@plant.local", "password": "SomePassword!123"},
    )
    assert unprov.status_code == 401

    wrong_pw = client.post(
        "/api/v1/auth/login-otp/request",
        json={"email": "saravananmk010@gmail.com", "password": "WrongPassword!999"},
    )
    assert wrong_pw.status_code == 401
    assert len(sent) == 0

    # Valid seeded Super Admin Email + Password dispatches 6-digit OTP
    req = client.post(
        "/api/v1/auth/login-otp/request",
        json={"email": "saravananmk010@gmail.com", "password": "Saravanan@123"},
    )
    assert req.status_code == 200, req.text
    assert len(sent) == 1
    otp_code = sent[0]["otp"]
    assert otp_code.isdigit() and len(otp_code) == 6

    # Verify via { email, otp_code } contract -> routes to /welcome on first login
    verify = client.post(
        "/api/v1/auth/login-otp/verify",
        json={"email": "saravananmk010@gmail.com", "otp_code": otp_code},
    )
    assert verify.status_code == 200, verify.text
    v_body = verify.json()
    assert v_body["roles"] == ["platform_super_admin"]
    assert v_body["profile_completed"] is False
    assert v_body["redirect_to"] == "/welcome"

    csrf_headers = {CSRF_HEADER_NAME: client.cookies.get(CSRF_COOKIE_NAME) or ""}

    # Complete profile on /welcome -> DB persisted & redirect_to role home
    prof = client.patch(
        "/api/v1/users/me/profile",
        json={
            "full_name": "Saravanan M K",
            "employee_id": "FS-ROOT-001",
            "phone_number": "+91-9876543210",
            "department": "Enterprise Platform",
            "designation": "Principal Super Admin",
            "plant_id": "PLANT-01",
            "shift": "day_a",
        },
        headers=csrf_headers,
    )
    assert prof.status_code == 200, prof.text
    assert prof.json()["profile_completed"] is True
    assert prof.json()["redirect_to"] == "/super-admin/control-plane"

    # Public self-registration is blocked in hybrid OTP mode
    pub_reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Unauthorized Self Signup",
            "email": "self@plant.local",
            "employee_id": "self.user",
            "password": "StrongPassword!2026",
            "requested_role": "machine_operator",
        },
    )
    assert pub_reg.status_code == 403

    # Super Admin creates Quality Engineer user WITH initial password & syncs Keycloak
    created = client.post(
        "/api/v1/admin/users",
        json={
            "email": "priya.qe@forgesight.local",
            "full_name": "Priya Nair",
            "password": "QualityPass!2026",
            "role": "quality_engineer",
            "plant_id": "PLANT-01",
            "zone_ids": ["ZONE-STAMP-01"],
            "department": "Quality Assurance",
            "shift": "day_a",
        },
        headers=csrf_headers,
    )
    assert created.status_code == 201, created.text
    c_body = created.json()
    assert c_body["roles"] == ["quality_engineer"]
    assert c_body["keycloak_sync_status"] == "synced"
    assert c_body["keycloak_user_id"] == "kc-uuid-priya.qe@forgesight.local"
    assert len(kc_syncs) == 1

    # Quality Engineer signs in cleanly with Email + Password -> 6-Digit OTP -> /welcome
    client.cookies.clear()
    bad_qe = client.post(
        "/api/v1/auth/login-otp/request",
        json={"email": "priya.qe@forgesight.local", "password": "NotHerPassword"},
    )
    assert bad_qe.status_code == 401

    qe_req = client.post(
        "/api/v1/auth/login-otp/request",
        json={"email": "priya.qe@forgesight.local", "password": "QualityPass!2026"},
    )
    assert qe_req.status_code == 200
    qe_otp = sent[-1]["otp"]
    qe_verify = client.post(
        "/api/v1/auth/login-otp/verify",
        json={"email": "priya.qe@forgesight.local", "otp_code": qe_otp},
    )
    assert qe_verify.status_code == 200
    assert qe_verify.json()["roles"] == ["quality_engineer"]
    assert qe_verify.json()["redirect_to"] == "/welcome"

    qe_headers = {CSRF_HEADER_NAME: client.cookies.get(CSRF_COOKIE_NAME) or ""}
    assert client.get("/api/v1/admin/users").status_code == 403
    assert (
        client.post(
            "/api/v1/admin/users",
            json={
                "email": "hacker@forgesight.local",
                "full_name": "Unauthorized",
                "password": "HackerPassword!123",
                "role": "platform_super_admin",
            },
            headers=qe_headers,
        ).status_code
        == 403
    )


def test_dev_origin_normalization_and_profile_patch_csrf_and_origin_enforcement(
    tmp_path: Path,
) -> None:
    sent: list[dict[str, Any]] = []

    def capture_sender(to_email: str, otp_code: str, expiry_seconds: int, scope: str) -> None:
        sent.append({"to": to_email, "otp": otp_code})

    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        app_env="development",
        tenant_id="v21-tenant",
        database_url=f"sqlite:///{(tmp_path / 'v21_origin.sqlite3').as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "models" / "missing.npz",
        auto_create_schema=True,
        auth_mode="hybrid",
        keycloak_issuer_url="http://127.0.0.1:8180/realms/forgesight-prod",
        keycloak_client_id="forgesight-web",
        allowed_origins="//127.0.0.1:5173,http://localhost:5173",
    )
    assert settings.cors_origins == ["http://127.0.0.1:5173", "http://localhost:5173"]

    app = create_app(settings)
    app.state.otp_sender = capture_sender

    with TestClient(app) as client:
        req = client.post(
            "/api/v1/auth/login-otp/request",
            json={"email": "saravananmk010@gmail.com", "password": "Saravanan@123"},
            headers={"Origin": "http://127.0.0.1:5173"},
        )
        assert req.status_code == 200
        verify = client.post(
            "/api/v1/auth/login-otp/verify",
            json={"email": "saravananmk010@gmail.com", "otp_code": sent[-1]["otp"]},
            headers={"Origin": "http://127.0.0.1:5173"},
        )
        assert verify.status_code == 200

        csrf_token = client.cookies.get(CSRF_COOKIE_NAME) or ""
        assert csrf_token

        # Unauthorized Origin -> 403
        bad_origin = client.patch(
            "/api/v1/users/me/profile",
            json={"full_name": "Should Fail"},
            headers={"Origin": "http://evil.example.com", CSRF_HEADER_NAME: csrf_token},
        )
        assert bad_origin.status_code == 403

        # Missing CSRF header -> 403
        missing_csrf = client.patch(
            "/api/v1/users/me/profile",
            json={"full_name": "Should Fail"},
            headers={"Origin": "http://127.0.0.1:5173"},
        )
        assert missing_csrf.status_code == 403

        # Valid Origin + CSRF -> 200
        ok = client.patch(
            "/api/v1/users/me/profile",
            json={
                "employee_id": "FS-ROOT-001",
                "full_name": "Saravanan M K",
                "plant_id": "PLANT-01",
                "shift": "day_a",
            },
            headers={"Origin": "http://127.0.0.1:5173", CSRF_HEADER_NAME: csrf_token},
        )
        assert ok.status_code == 200
        assert ok.json()["status"] == "updated"
        assert ok.json()["profile_completed"] is True


def test_keycloak_realm_resolution_missing_role_autocreate_and_failure_status(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import httpx2

    # Realm is inferred from KEYCLOAK_ISSUER_URL even when KEYCLOAK_ADMIN_BASE_URL is set.
    s = Settings(
        app_api_key=SecretStr(TEST_KEY),
        database_url=f"sqlite:///{(tmp_path / 'kc_unit.sqlite3').as_posix()}",
        auth_mode="hybrid",
        keycloak_issuer_url="http://127.0.0.1:8180/realms/forgesight",
        keycloak_admin_base_url="http://127.0.0.1:8180",
        keycloak_client_id="forgesight-frontend",
        keycloak_admin_username="Admin",
        keycloak_admin_password=SecretStr("Admin@123"),
    )
    assert _resolve_keycloak_admin_base(s) == ("http://127.0.0.1:8180", "forgesight")

    created_roles: list[str] = []
    mapped_roles: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path == "/realms/master/protocol/openid-connect/token":
            return httpx2.Response(200, json={"access_token": "adm-tok"})
        if request.method == "POST" and path == "/admin/realms/forgesight/users":
            return httpx2.Response(
                201, headers={"location": "http://127.0.0.1:8180/admin/realms/forgesight/users/kc-99"}
            )
        if request.method == "GET" and path == "/admin/realms/forgesight/roles/plant_admin":
            if "plant_admin" not in created_roles:
                return httpx2.Response(404)
            return httpx2.Response(200, json={"id": "role-pa", "name": "plant_admin"})
        if request.method == "POST" and path == "/admin/realms/forgesight/roles":
            created_roles.append("plant_admin")
            return httpx2.Response(201)
        if request.method == "GET" and "/roles/" in path:
            return httpx2.Response(404)
        if request.method == "POST" and path.endswith("/role-mappings/realm"):
            mapped_roles.append(request.content.decode())
            return httpx2.Response(204)
        return httpx2.Response(404)

    transport = httpx2.MockTransport(handler)
    real_client = httpx2.Client
    monkeypatch.setattr(
        httpx2,
        "Client",
        lambda **kwargs: real_client(transport=transport, **kwargs),
    )

    res = provision_keycloak_user(
        email="sachin@forgesight.local",
        username="sachin@forgesight.local",
        full_name="Sachin",
        role="plant_admin",
        tenant_id="local-development",
        plant_id="PLANT-01",
        zone_ids=["ZONE-STAMP-01"],
        department="Operations",
        shift="day_a",
        settings=s,
        password="ValidPassword!1",
    )
    assert res.synced is True
    assert res.status == "synced"
    assert res.keycloak_user_id == "kc-99"
    assert created_roles == ["plant_admin"]
    assert mapped_roles

    # Missing admin password returns 'failed' (never silently 'pending').
    no_pw = s.model_copy(update={"keycloak_admin_password": None})
    fail_res = provision_keycloak_user(
        email="sachin@forgesight.local",
        username="sachin@forgesight.local",
        full_name="Sachin",
        role="plant_admin",
        tenant_id="local-development",
        plant_id="PLANT-01",
        zone_ids=["ZONE-STAMP-01"],
        department=None,
        shift=None,
        settings=no_pw,
    )
    assert fail_res.synced is False
    assert fail_res.status == "failed"


