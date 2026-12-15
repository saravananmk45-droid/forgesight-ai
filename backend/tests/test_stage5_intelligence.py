"""Stage 5 tests for all six differentiating ForgeSight intelligence pillars and guards."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.ml.baseline import train_patch_model
from forgesight.security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME

TEST_KEY = "test-only-secret-0123456789abcdef0123456789"


def _structured_png(seed: int, anomaly: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:128, 0:128]
    base = 110 + 18 * np.sin(xx / 9.0) + 12 * np.cos(yy / 11.0) + rng.normal(0, 2.0, (128, 128))
    arr = np.clip(base, 0, 255).astype(np.uint8)
    if anomaly:
        arr[80:112, 80:112] = 250
    buf = BytesIO()
    Image.fromarray(arr, mode="L").save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def s5_client(tmp_path: Path) -> Iterator[TestClient]:
    train_dir = tmp_path / "train" / "normal"
    train_dir.mkdir(parents=True)
    for idx in range(3):
        (train_dir / f"n{idx}.png").write_bytes(_structured_png(10 + idx))
    model_path = tmp_path / "models" / "intel.npz"
    train_patch_model(
        sorted(train_dir.glob("*.png")),
        model_path,
        product_code="PN-INT",
        asset_external_id="STN-INT",
        source_description="Stage 5 fixture",
        rights_reference="synthetic",
    )
    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="stage5-tenant",
        database_url=f"sqlite:///{(tmp_path / 'stage5.sqlite3').as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=model_path,
        auto_create_schema=True,
        allowed_origins="http://testserver",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def test_six_intelligence_pillars_and_safety_guards(s5_client: TestClient) -> None:
    login = s5_client.post("/api/v1/auth/login", json={"api_key": TEST_KEY})
    assert login.status_code == 200
    h = {CSRF_HEADER_NAME: str(s5_client.cookies.get(CSRF_COOKIE_NAME))}

    # Create two users: ml.eng (proposer) & qe.approver (approver)
    assert (
        s5_client.post(
            "/api/v1/users",
            json={
                "username": "ml.eng",
                "email": "ml@local",
                "display_name": "ML Eng",
                "password": "LongSecurePassword!123",
                "roles": ["ai_ml_engineer"],
            },
            headers=h,
        ).status_code
        == 201
    )
    assert (
        s5_client.post(
            "/api/v1/users",
            json={
                "username": "qe.lead",
                "email": "qe@local",
                "display_name": "QE Lead",
                "password": "LongSecurePassword!123",
                "roles": ["quality_engineer"],
            },
            headers=h,
        ).status_code
        == 201
    )
    assert (
        s5_client.post(
            "/api/v1/assets",
            json={"external_id": "STN-INT", "name": "Intel Station", "asset_type": "workstation"},
            headers=h,
        ).status_code
        == 201
    )

    # Ingest homogeneous cure_temp + mixed-unit pressure readings
    now = datetime.now(UTC)
    for idx, temp_val in enumerate(["180.0", "182.0", "184.0", "186.0", "210.0"]):
        obs = (now - timedelta(minutes=10 - idx)).strftime("%Y-%m-%dT%H:%M:%SZ")
        assert (
            s5_client.post(
                "/api/v1/assets/STN-INT/measurements",
                json={
                    "source_system": "plc",
                    "source_id": f"T-{idx}",
                    "parameter": "cure_temp",
                    "value": temp_val,
                    "unit": "C",
                    "observed_at": obs,
                    "quality_flag": "suspect" if idx == 4 else "valid",
                },
                headers=h,
            ).status_code
            == 201
        )
    for idx, (val, unit) in enumerate([("6.5", "bar"), ("95.0", "psi")]):
        obs = (now - timedelta(minutes=5 - idx)).strftime("%Y-%m-%dT%H:%M:%SZ")
        assert (
            s5_client.post(
                "/api/v1/assets/STN-INT/measurements",
                json={
                    "source_system": "plc",
                    "source_id": f"P-{idx}",
                    "parameter": "pressure",
                    "value": val,
                    "unit": unit,
                    "observed_at": obs,
                    "quality_flag": "valid",
                },
                headers=h,
            ).status_code
            == 201
        )

    # Record maintenance within 24h
    assert (
        s5_client.post(
            "/api/v1/assets/STN-INT/maintenance-records",
            json={
                "source_system": "cmms",
                "source_id": "WO-55",
                "category": "tooling_swap",
                "summary": "Replaced fixture clamp before shift",
                "occurred_at": (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            headers=h,
        ).status_code
        == 201
    )

    # Sparse Forecast (< 5 scored inspections) MUST suppress numeric forecast
    sparse_fc = s5_client.post(
        "/api/v1/intelligence/forecasts",
        json={"asset_external_id": "STN-INT", "product_code": "PN-INT", "horizon_inspections": 15},
        headers=h,
    )
    assert sparse_fc.status_code == 201
    assert sparse_fc.json()["status"] == "insufficient_data"
    assert sparse_fc.json()["projected_score"] is None

    # Upload 6 inspections (last 2 anomalous) so forecast computes trend
    insp_ids: list[str] = []
    for idx in range(6):
        resp = s5_client.post(
            "/api/v1/inspections",
            data={
                "asset_external_id": "STN-INT",
                "source_id": f"OBS-{idx}",
                "product_code": "PN-INT",
                "batch_id": "B-5",
            },
            files={
                "image": (
                    f"i{idx}.png",
                    _structured_png(50 + idx, anomaly=idx >= 4),
                    "image/png",
                )
            },
            headers=h,
        )
        assert resp.status_code == 201
        insp_ids.append(resp.json()["id"])

    # Record human review for Quality Memory link
    rev = s5_client.post(
        f"/api/v1/inspections/{insp_ids[-1]}/reviews",
        json={"disposition": "confirmed_defect", "reason": "Verified edge defect"},
        headers=h,
    )
    assert rev.status_code == 201
    rev_id = rev.json()["id"]

    with TestClient(s5_client.app) as ml_c, TestClient(s5_client.app) as qe_c:
        ml_c.post(
            "/api/v1/auth/login",
            json={"username": "ml.eng", "password": "LongSecurePassword!123"},
        )
        ml_h = {CSRF_HEADER_NAME: str(ml_c.cookies.get(CSRF_COOKIE_NAME))}
        qe_c.post(
            "/api/v1/auth/login",
            json={"username": "qe.lead", "password": "LongSecurePassword!123"},
        )
        qe_h = {CSRF_HEADER_NAME: str(qe_c.cookies.get(CSRF_COOKIE_NAME))}

        # 1. Process Fingerprint: cure_temp enveloped, pressure suppressed due to mixed_units
        fp_resp = ml_c.post(
            "/api/v1/intelligence/fingerprints",
            json={"asset_external_id": "STN-INT", "product_code": "PN-INT", "version": "1.0.0"},
            headers=ml_h,
        )
        assert fp_resp.status_code == 201
        fp_body = fp_resp.json()
        assert fp_body["envelope"]["parameters"]["cure_temp"]["status"] == "enveloped"
        assert fp_body["envelope"]["parameters"]["pressure"]["status"] == "mixed_units"

        # Approve by distinct QE succeeds.
        fp_app = qe_c.post(
            f"/api/v1/intelligence/fingerprints/{fp_body['id']}/approve", headers=qe_h
        )
        assert fp_app.status_code == 200
        assert fp_app.json()["status"] == "approved"

        # 2. Computed Degradation Forecast (>= 5 scores)
        fc_resp = ml_c.post(
            "/api/v1/intelligence/forecasts",
            json={
                "asset_external_id": "STN-INT",
                "product_code": "PN-INT",
                "horizon_inspections": 20,
            },
            headers=ml_h,
        )
        assert fc_resp.status_code == 201
        assert fc_resp.json()["status"] == "computed"
        assert fc_resp.json()["projected_score"] is not None

        # 3. Explainable Root-Cause Investigator (AI-003 epistemic notice + candidates only)
        inv_resp = qe_c.post(
            "/api/v1/intelligence/investigations",
            json={"inspection_id": insp_ids[-1]},
            headers=qe_h,
        )
        assert inv_resp.status_code == 201
        inv_body = inv_resp.json()
        assert "Correlation does not prove root cause" in inv_body["epistemic_notice"]
        assert any(
            cf["kind"] == "candidate_factor" for cf in inv_body["candidate_factors"]
        )

        # 4. Adaptive Inspection Plan (mandatory floor < 0.1 rejected 422; recent maint -> 1.0)
        assert (
            ml_c.post(
                "/api/v1/intelligence/adaptive-plans",
                json={
                    "asset_external_id": "STN-INT",
                    "product_code": "PN-INT",
                    "mandatory_floor": 0.05,
                },
                headers=ml_h,
            ).status_code
            == 422
        )
        plan_resp = ml_c.post(
            "/api/v1/intelligence/adaptive-plans",
            json={"asset_external_id": "STN-INT", "product_code": "PN-INT", "mandatory_floor": 0.2},
            headers=ml_h,
        )
        assert plan_resp.status_code == 201
        assert plan_resp.json()["recommended_rate"] == 1.0
        assert plan_resp.json()["status"] == "proposed"

        plan_appr = qe_c.post(
            f"/api/v1/intelligence/adaptive-plans/{plan_resp.json()['id']}/approve",
            json={"decision": "approved", "rationale": "Verified 100% check after clamp swap"},
            headers=qe_h,
        )
        assert plan_appr.status_code == 200
        assert plan_appr.json()["status"] == "approved"

        # 5. Quality Memory & Learning Loop (no auto-retraining)
        ds = ml_c.post(
            "/api/v1/datasets",
            json={"name": "curated-edge-defects", "domain_stage": "assembly", "description": "QM"},
            headers=ml_h,
        ).json()["id"]
        dsv = ml_c.post(
            f"/api/v1/datasets/{ds}/versions",
            json={
                "version": "1.0.0",
                "source_url": "local://quality-memory",
                "license_id": "internal",
                "rights_reference": "reviewed",
                "rights_reviewed": True,
                "acquisition_date": "2026-12-11",
                "manifest_sha256": hashlib.sha256(b"qm-manifest").hexdigest(),
                "image_count": 1,
                "normal_count": 0,
                "anomaly_count": 1,
            },
            headers=ml_h,
        ).json()["id"]
        qm = qe_c.post(
            "/api/v1/intelligence/quality-memory",
            json={
                "inspection_id": insp_ids[-1],
                "review_id": rev_id,
                "defect_category": "surface_scratch",
                "notes": "Post-tooling check edge scratch",
            },
            headers=qe_h,
        )
        assert qm.status_code == 201
        qm_prom = qe_c.post(
            f"/api/v1/intelligence/quality-memory/{qm.json()['id']}/adjudicate",
            json={
                "adjudication_status": "promoted",
                "promoted_dataset_version_id": dsv,
                "notes": "Promoted to reviewed benchmark corpus only",
            },
            headers=qe_h,
        )
        assert qm_prom.status_code == 200
        assert qm_prom.json()["adjudication_status"] == "promoted"

        # 6. What-If Simulator: out-of-domain blocked (422); in-domain succeeds (201)
        ood_sim = ml_c.post(
            "/api/v1/intelligence/simulations",
            json={
                "asset_external_id": "STN-INT",
                "product_code": "PN-INT",
                "scenario_name": "Invalid extreme overheat",
                "proposed_parameters": {"cure_temp": 999.0},
            },
            headers=ml_h,
        )
        assert ood_sim.status_code == 422

        in_sim = ml_c.post(
            "/api/v1/intelligence/simulations",
            json={
                "asset_external_id": "STN-INT",
                "product_code": "PN-INT",
                "scenario_name": "Nominal cure shift",
                "proposed_parameters": {"cure_temp": 185.0},
            },
            headers=ml_h,
        )
        assert in_sim.status_code == 201
        assert in_sim.json()["outputs"]["advisory_only"] is True
        assert "not a machine setpoint" in in_sim.json()["uncertainty_notice"]
