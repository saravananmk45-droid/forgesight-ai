"""Stage 6 & 7 tests: full cross-module integration, demo seed isolation, and performance SLA."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import create_engine, inspect, text

from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.ml.baseline import train_patch_model
from forgesight.security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME

TEST_KEY = "test-only-secret-0123456789abcdef0123456789"


def _png_bytes(seed: int, anomaly: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:128, 0:128]
    arr = np.clip(
        110 + 18 * np.sin(xx / 9.0) + 12 * np.cos(yy / 11.0) + rng.normal(0, 2.0, (128, 128)),
        0,
        255,
    ).astype(np.uint8)
    if anomaly:
        arr[80:112, 80:112] = 250
    buf = BytesIO()
    Image.fromarray(arr, mode="L").save(buf, format="PNG")
    return buf.getvalue()


def test_end_to_end_cross_layer_integration_and_latency_sla(tmp_path: Path) -> None:
    train_dir = tmp_path / "train" / "normal"
    train_dir.mkdir(parents=True)
    for i in range(4):
        (train_dir / f"tr_{i}.png").write_bytes(_png_bytes(10 + i))
    model_path = tmp_path / "models" / "prod_patch.npz"
    meta = train_patch_model(
        sorted(train_dir.glob("*.png")),
        model_path,
        product_code="PN-E2E",
        asset_external_id="WS-E2E-01",
        source_description="Integrated pipeline test",
        rights_reference="synthetic",
    )
    artifact_sha = str(meta["artifact_sha256"])

    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="integ-tenant",
        database_url=f"sqlite:///{(tmp_path / 'integ.sqlite3').as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "models" / "unused.npz",
        auto_create_schema=True,
        allowed_origins="http://testserver",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.post("/api/v1/auth/login", json={"api_key": TEST_KEY}).status_code == 200
        h = {CSRF_HEADER_NAME: str(client.cookies.get(CSRF_COOKIE_NAME))}

        # Hierarchy + Product + Batch + Maintenance + Measurements
        assert (
            client.post(
                "/api/v1/assets",
                json={"external_id": "PLT-E2E", "name": "Plant E2E", "asset_type": "plant"},
                headers=h,
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/assets",
                json={
                    "external_id": "WS-E2E-01",
                    "name": "Station 1",
                    "asset_type": "workstation",
                    "parent_external_id": "PLT-E2E",
                },
                headers=h,
            ).status_code
            == 201
        )
        prod_id = client.post(
            "/api/v1/products",
            json={"product_code": "PN-E2E", "variant_code": "A", "revision": "1.0", "name": "Part"},
            headers=h,
        ).json()["id"]
        batch_id = client.post(
            "/api/v1/batches",
            json={"asset_external_id": "WS-E2E-01", "product_id": prod_id, "batch_code": "LOT-E2E"},
            headers=h,
        ).json()["id"]

        now = datetime.now(UTC)
        meas_ids: list[str] = []
        for idx, val in enumerate(["7.0", "7.1", "7.2", "7.3", "8.9"]):
            m_resp = client.post(
                "/api/v1/assets/WS-E2E-01/measurements",
                json={
                    "source_system": "plc",
                    "source_id": f"P-E2E-{idx}",
                    "parameter": "clamp_bar",
                    "value": val,
                    "unit": "bar",
                    "observed_at": (now - timedelta(minutes=8 - idx)).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    ),
                    "quality_flag": "valid",
                },
                headers=h,
            )
            assert m_resp.status_code == 201
            meas_ids.append(m_resp.json()["id"])

        # Register users & deploy ModelVersion via SoD
        for uname, role in [("ml.i", "ai_ml_engineer"), ("qe.i", "quality_engineer")]:
            assert (
                client.post(
                    "/api/v1/users",
                    json={
                        "username": uname,
                        "email": f"{uname}@local",
                        "display_name": uname,
                        "password": "LongSecurePassword!123",
                        "roles": [role],
                    },
                    headers=h,
                ).status_code
                == 201
            )

        with TestClient(app) as ml_c, TestClient(app) as qe_c:
            ml_c.post(
                "/api/v1/auth/login",
                json={"username": "ml.i", "password": "LongSecurePassword!123"},
            )
            ml_h = {CSRF_HEADER_NAME: str(ml_c.cookies.get(CSRF_COOKIE_NAME))}
            qe_c.post(
                "/api/v1/auth/login",
                json={"username": "qe.i", "password": "LongSecurePassword!123"},
            )
            qe_h = {CSRF_HEADER_NAME: str(qe_c.cookies.get(CSRF_COOKIE_NAME))}

            m_id = ml_c.post(
                "/api/v1/models",
                json={
                    "name": "e2e-patch",
                    "task_type": "anomaly",
                    "asset_external_id": "WS-E2E-01",
                    "product_code": "PN-E2E",
                },
                headers=ml_h,
            ).json()["id"]
            mv_id = ml_c.post(
                f"/api/v1/models/{m_id}/versions",
                json={
                    "version": "1.0.0",
                    "artifact_path": str(model_path),
                    "artifact_sha256": artifact_sha,
                    "intended_use": "E2E validation",
                    "limitations": "Synthetic",
                },
                headers=ml_h,
            ).json()["id"]
            assert (
                ml_c.post(
                    f"/api/v1/models/{m_id}/versions/{mv_id}/transition",
                    json={"target_status": "evaluated"},
                    headers=ml_h,
                ).status_code
                == 200
            )
            appr = ml_c.post(
                "/api/v1/approvals",
                json={
                    "target_type": "model_version",
                    "target_id": mv_id,
                    "artifact_sha256": artifact_sha,
                    "scope_summary": "E2E patch deploy",
                    "reason": "Integrated test",
                },
                headers=ml_h,
            ).json()["id"]
            assert (
                qe_c.post(
                    f"/api/v1/approvals/{appr}/decide",
                    json={
                        "decision": "approved",
                        "artifact_sha256": artifact_sha,
                        "decision_reason": "Approved for E2E",
                    },
                    headers=qe_h,
                ).status_code
                == 200
            )
            assert (
                qe_c.post(
                    f"/api/v1/models/{m_id}/versions/{mv_id}/transition",
                    json={"target_status": "approved", "approval_id": appr},
                    headers=qe_h,
                ).status_code
                == 200
            )
            assert (
                qe_c.post(
                    f"/api/v1/models/{m_id}/versions/{mv_id}/transition",
                    json={"target_status": "deployed"},
                    headers=qe_h,
                ).status_code
                == 200
            )

        # Submit 6 live inspections & measure CPU API p95 latency
        latencies_ms: list[float] = []
        insp_ids: list[str] = []
        for idx in range(6):
            t0 = time.perf_counter()
            resp = client.post(
                "/api/v1/inspections",
                data={
                    "asset_external_id": "WS-E2E-01",
                    "source_id": f"E2E-OBS-{idx}",
                    "product_code": "PN-E2E",
                    "batch_id": "LOT-E2E",
                },
                files={
                    "image": (
                        f"img{idx}.png",
                        _png_bytes(60 + idx, anomaly=idx == 5),
                        "image/png",
                    )
                },
                headers=h,
            )
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            assert resp.status_code == 201
            insp_ids.append(resp.json()["id"])

        assert float(np.percentile(latencies_ms, 95)) < 500.0

        # Fingerprint -> Forecast -> Investigator -> Adaptive Plan -> Simulation -> Review
        assert (
            client.post(
                "/api/v1/intelligence/fingerprints",
                json={"asset_external_id": "WS-E2E-01", "product_code": "PN-E2E", "version": "1.0"},
                headers=h,
            ).status_code
            == 201
        )
        fc = client.post(
            "/api/v1/intelligence/forecasts",
            json={
                "asset_external_id": "WS-E2E-01",
                "product_code": "PN-E2E",
                "horizon_inspections": 15,
            },
            headers=h,
        )
        assert fc.status_code == 201 and fc.json()["status"] == "computed"

        assert (
            client.post(
                f"/api/v1/inspections/{insp_ids[-1]}/measurement-associations",
                json={"measurement_id": meas_ids[-1], "reason": "Observed pressure spike"},
                headers=h,
            ).status_code
            == 201
        )
        pkt = client.post(
            "/api/v1/intelligence/investigations",
            json={"inspection_id": insp_ids[-1]},
            headers=h,
        )
        assert pkt.status_code == 201
        assert len(pkt.json()["candidate_factors"]) >= 1

        sim = client.post(
            "/api/v1/intelligence/simulations",
            json={
                "asset_external_id": "WS-E2E-01",
                "product_code": "PN-E2E",
                "scenario_name": "Midpoint pressure",
                "proposed_parameters": {"clamp_bar": 7.2},
            },
            headers=h,
        )
        assert sim.status_code == 201

        assert (
            client.post(
                f"/api/v1/inspections/{insp_ids[-1]}/reviews",
                json={
                    "disposition": "confirmed_defect",
                    "reason": "Verified in Stage 6 integration",
                },
                headers=h,
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/v1/batches/{batch_id}/status", json={"status": "completed"}, headers=h
            ).status_code
            == 200
        )
        rpt = client.get("/api/v1/reports/inspections").json()
        assert rpt["total_inspections"] == 6
        assert rpt["total_reviews"] == 1
        assert rpt["unresolved_inspections"] == 0


def test_seed_demo_script_creates_isolated_demo_db(tmp_path: Path) -> None:
    import sys

    sys.path.insert(0, str(Path(__file__).parents[2] / "scripts"))
    import seed_demo

    demo_dir = tmp_path / "storage-demo-test"
    res = seed_demo.seed_demo(demo_dir, reset=True)
    db_file = Path(res["database"])
    assert db_file.is_file()
    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    try:
        tables = set(inspect(engine).get_table_names())
        assert {"assets", "quality_forecasts", "adaptive_inspection_plans", "simulation_runs"} <= (
            tables
        )
        with engine.connect() as conn:
            count = int(conn.execute(text("SELECT COUNT(*) FROM assets")).scalar_one())
            assert count == 3
    finally:
        engine.dispose()
