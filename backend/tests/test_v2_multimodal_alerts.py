"""End-to-end tests for v2.0 7-role RBAC, streams, video upload, Gemini VLM, and alerts."""

from __future__ import annotations

from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME

TEST_KEY = "test-only-secret-0123456789abcdef0123456789"


def _png_bytes(color: tuple[int, int, int] = (40, 80, 120)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="PNG")
    return buf.getvalue()


def _fake_mp4_bytes() -> bytes:
    return b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + (b"\x00" * 64)


@pytest.fixture()
def v2_client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="v2-tenant",
        database_url=f"sqlite:///{(tmp_path / 'v2.sqlite3').as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "models" / "missing.npz",
        auto_create_schema=True,
        gemini_mode="mock",
        alert_cooldown_seconds=60,
        allowed_origins="http://testserver",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def _login_user(client: TestClient, username: str, password: str) -> dict[str, str]:
    client.cookies.clear()
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    return {CSRF_HEADER_NAME: csrf}


def test_register_7_roles_streams_video_gemini_ws_and_alert_sla(v2_client: TestClient) -> None:
    # 1. Self-service Sign-Up for Plant Admin, Machine Operator, Quality Engineer, Auditor
    for emp_id, email, role in [
        ("plant.mgr", "pm@local", "plant_admin"),
        ("op.weld", "op@local", "machine_operator"),
        ("qe.lead", "qe@local", "quality_engineer"),
        ("aud.iso", "aud@local", "compliance_auditor"),
    ]:
        reg = v2_client.post(
            "/api/v1/auth/register",
            json={
                "full_name": emp_id.title(),
                "email": email,
                "employee_id": emp_id,
                "password": "SecurePassword!2026",
                "requested_role": role,
                "plant_id": "PLANT-01",
                "zone_ids": ["ZONE-WELD-02"],
                "shift": "day_a",
            },
        )
        assert reg.status_code == 201, reg.text
        assert reg.json()["roles"] == [role]

    # 2. Plant Admin creates Plant -> Zone -> Machine, ZoneTerminal, and CameraStream
    pm_headers = _login_user(v2_client, "plant.mgr", "SecurePassword!2026")
    assert (
        v2_client.post(
            "/api/v1/assets",
            json={"external_id": "PLANT-01", "name": "Plant 01", "asset_type": "plant"},
            headers=pm_headers,
        ).status_code
        == 201
    )
    assert (
        v2_client.post(
            "/api/v1/assets",
            json={
                "external_id": "ZONE-WELD-02",
                "name": "BiW Weld Zone 2",
                "asset_type": "zone",
                "parent_external_id": "PLANT-01",
                "manufacturing_stage": "welding",
            },
            headers=pm_headers,
        ).status_code
        == 201
    )
    assert (
        v2_client.post(
            "/api/v1/assets",
            json={
                "external_id": "WELD-04",
                "name": "Weld Robot 04",
                "asset_type": "machine",
                "parent_external_id": "ZONE-WELD-02",
                "manufacturing_stage": "welding",
            },
            headers=pm_headers,
        ).status_code
        == 201
    )

    term = v2_client.post(
        "/api/v1/terminals",
        json={
            "zone_external_id": "ZONE-WELD-02",
            "terminal_code": "HMI-WELD-02",
            "qe_emails": ["qe@local"],
            "maint_emails": ["maint@local"],
        },
        headers=pm_headers,
    )
    assert term.status_code == 201

    stream = v2_client.post(
        "/api/v1/streams",
        json={
            "machine_external_id": "WELD-04",
            "name": "Weld Seam Cam 04",
            "protocol": "mp4_simulator",
            "stream_uri": "./storage/samples/weld_loop.mp4",
            "target_fps": 2.0,
        },
        headers=pm_headers,
    )
    assert stream.status_code == 201
    stream_id = stream.json()["id"]
    assert (
        v2_client.post(f"/api/v1/streams/{stream_id}/probe", headers=pm_headers).status_code
        == 200
    )
    assert v2_client.get(f"/api/v1/streams/{stream_id}/preview").status_code == 200

    # 3. Operator connects to Zone WebSocket, uploads video + triggers simulated crack detection
    op_headers = _login_user(v2_client, "op.weld", "SecurePassword!2026")
    with v2_client.websocket_connect("/api/v1/ws/zones/ZONE-WELD-02/alerts") as ws:
        sim = v2_client.post(
            f"/api/v1/streams/{stream_id}/simulate-detection?defect_mode=hairline_crack_critical",
            headers=op_headers,
        )
        assert sim.status_code == 200
        sim_body = sim.json()
        assert sim_body["severity"] == "CRITICAL_STOP"
        assert sim_body["defect_category"] == "hairline_crack"
        alert_id = sim_body["alert_id"]
        assert alert_id is not None

        ws_msg = ws.receive_json()
        assert ws_msg["event_type"] == "CRITICAL_STOP_ALERT"
        assert "ZONE-WELD-02" in ws_msg["tts_announcement"]
        assert "WELD-04" in ws_msg["tts_announcement"]

    # 4. Cooldown deduplication on second immediate detection (<60s)
    sim2 = v2_client.post(
        f"/api/v1/streams/{stream_id}/simulate-detection?defect_mode=hairline_crack_critical",
        headers=op_headers,
    )
    assert sim2.status_code == 200
    alert2_id = sim2.json()["alert_id"]

    # 5. Track 2 Video upload with Gemini analysis
    vid_resp = v2_client.post(
        "/api/v1/inspections/videos",
        data={
            "asset_external_id": "WELD-04",
            "source_id": "VID-UPLOAD-001",
            "product_code": "CHASSIS-X",
            "batch_id": "BATCH-99",
        },
        files={"video": ("crack_weld_clip.mp4", _fake_mp4_bytes(), "video/mp4")},
        headers=op_headers,
    )
    assert vid_resp.status_code == 202, vid_resp.text
    vid_insp_id = vid_resp.json()["id"]
    artifacts = v2_client.get(f"/api/v1/inspections/{vid_insp_id}/artifacts")
    assert artifacts.status_code == 200
    assert any(a["artifact_type"] == "raw_video" for a in artifacts.json())
    assert any(a["artifact_type"] == "keyframe" for a in artifacts.json())
    gemini = v2_client.get(f"/api/v1/inspections/{vid_insp_id}/gemini-analysis")
    assert gemini.status_code == 200
    assert gemini.json()["defect_category"] == "hairline_crack"

    # 6. Operator acknowledges alert; Operator CANNOT resolve quality alert (403)
    ack = v2_client.post(
        f"/api/v1/alerts/{alert_id}/acknowledge",
        json={"machine_stopped_confirmed": True, "note": "Machine stopped via SOP"},
        headers=op_headers,
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"
    assert ack.json()["machine_stopped_at"] is not None

    forbidden_resolve = v2_client.post(
        f"/api/v1/alerts/{alert_id}/resolve",
        json={"disposition": "confirmed_defect", "note": "Operator cannot resolve"},
        headers=op_headers,
    )
    assert forbidden_resolve.status_code == 403

    # 7. Quality Engineer resolves alert & verifies cooldown deduplication status on alert2
    qe_headers = _login_user(v2_client, "qe.lead", "SecurePassword!2026")
    resolved = v2_client.post(
        f"/api/v1/alerts/{alert_id}/resolve",
        json={
            "disposition": "confirmed_defect",
            "note": "Verified crack; die scheduled for repair",
        },
        headers=qe_headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    alerts_list = v2_client.get("/api/v1/alerts").json()
    alert2_row = next(a for a in alerts_list if a["id"] == alert2_id)
    assert alert2_row["deduplicated_parent_id"] == alert_id
    assert any(d["status"] == "deduplicated" for d in alert2_row["deliveries"])

    # 8. Compliance Auditor verifies SHA-256 chain & SLA report, barred from mutations (403)
    aud_headers = _login_user(v2_client, "aud.iso", "SecurePassword!2026")
    chain = v2_client.get("/api/v1/audit-events/verify-chain")
    assert chain.status_code == 200
    assert chain.json()["chain_valid"] is True
    sla = v2_client.get("/api/v1/alerts/sla-report")
    assert sla.status_code == 200
    assert sla.json()["resolved_alerts"] >= 1
    assert (
        v2_client.post(
            "/api/v1/assets",
            json={"external_id": "RO-BLOCK", "name": "Blocked", "asset_type": "plant"},
            headers=aud_headers,
        ).status_code
        == 403
    )
