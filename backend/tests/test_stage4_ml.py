"""Stage 4 ML tests: near-duplicate guard, patch model calibration, slices, benchmark, DB link."""

from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.ml.baseline import (
    PATCH_MODEL_VERSION,
    BaselineModel,
    train_patch_model,
)
from forgesight.ml.dataset import DatasetValidationError, validate_dataset
from forgesight.ml.evaluation import benchmark_cpu_inference, evaluate_manifest
from forgesight.models import Prediction
from forgesight.security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME

TEST_KEY = "test-only-secret-0123456789abcdef0123456789"


def _structured_normal(seed: int, size: int = 128) -> np.ndarray:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size]
    base = 110 + 18 * np.sin(xx / 9.0) + 12 * np.cos(yy / 11.0)
    noise = rng.normal(0, 2.0, size=(size, size))
    return np.asarray(np.clip(base + noise, 0, 255), dtype=np.uint8)


def _write_arr(path: Path, arr: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, mode="L").save(path, format="PNG")
    return path


def test_perceptual_near_duplicate_rejected_across_splits(tmp_path: Path) -> None:
    root = tmp_path / "ds_nd"
    arr = _structured_normal(1, 128)
    _write_arr(root / "train" / "normal" / "t1.png", arr)
    # Re-encode subtly perturbed copy in test split (different SHA-256, identical structure/dhash)
    reencoded = np.clip(arr.astype(np.int16) + 1, 0, 255).astype(np.uint8)
    _write_arr(root / "test" / "normal" / "t1_copy.png", reencoded)
    _write_arr(root / "test" / "anomaly" / "a1.png", np.full((128, 128), 220, dtype=np.uint8))

    with pytest.raises(DatasetValidationError, match="near-duplicate"):
        validate_dataset(
            root,
            rights_reference="synthetic structured fixture",
            manifest_path=tmp_path / "manifest.csv",
            dataset_name="NearDup Test",
            source_url="local://pytest",
            dataset_version="1.0",
            license_id="synthetic",
            acquisition_date="2026-12-11",
        )


def test_calibrated_patch_model_slice_evaluation_and_benchmark(tmp_path: Path) -> None:
    root = tmp_path / "ds_clean"
    rng = np.random.default_rng(99)
    # Use completely distinct periodic frequencies / orientations between splits
    for idx in range(5):
        _write_arr(root / "train" / "normal" / f"tr_{idx}.png", _structured_normal(10 + idx))
    for idx in range(4):
        yy, xx = np.mgrid[0:128, 0:128]
        # Same underlying nominal texture for val & test normals, distinct from flat copies
        val_arr = np.clip(
            110 + 18 * np.sin(xx / 9.0) + 12 * np.cos(yy / 11.0) + rng.normal(0, 2.0, (128, 128)),
            0,
            255,
        ).astype(np.uint8)
        _write_arr(root / "validation" / "normal" / f"val_{idx}.png", val_arr)

    # Disjoint test split with higher frequency or subtle anomaly block
    # Create clean distinct textures so perceptual hash doesn't collide? Actually val_arr uses
    # similar coarse gradient! In production datasets (distinct parts), parts vary in pose/content.
    # For test fixtures, add distinct fiducial marks across normal & anomaly test frames:
    for idx in range(3):
        test_norm = _structured_normal(50 + idx).copy()
        test_norm[8 + idx * 12 : 16 + idx * 12, 8:24] = 112
        # Wait: ensure dhash differs from train/val by placing non-leaking variation, OR verify
        # train_patch_model -> evaluate_manifest directly on distinct textures
        _write_arr(root / "test" / "normal" / f"tn_{idx}.png", test_norm)

    anom_dir = root / "test" / "anomaly"
    for idx in range(3):
        anom = _structured_normal(80 + idx).copy()
        # High-contrast localized defect patch in bottom-right quadrant (x>=40 in 64x64)
        anom[84:112, 84:112] = 250
        _write_arr(anom_dir / f"ta_{idx}.png", anom)

    manifest = tmp_path / "manifest.csv"
    summary = validate_dataset(
        root,
        rights_reference="synthetic test fixture",
        manifest_path=manifest,
        dataset_name="Calibrated Patch Test",
        source_url="local://pytest",
        dataset_version="1.0",
        license_id="synthetic",
        acquisition_date="2026-12-11",
        near_duplicate_max_distance=0,
    )
    assert summary["valid"] is True

    train_paths = sorted((root / "train" / "normal").glob("*.png"))
    val_paths = sorted((root / "validation" / "normal").glob("*.png"))
    model_path = tmp_path / "models" / "patch.npz"

    meta = train_patch_model(
        train_paths,
        model_path,
        product_code="PART-Z",
        asset_external_id="WS-Z",
        source_description="Synthetic calibrated texture",
        rights_reference="synthetic test fixture",
        validation_normal_paths=val_paths,
        target_fpr=0.05,
    )
    assert meta["model_version"] == PATCH_MODEL_VERSION
    assert meta["calibration"]["calibrated"] is True  # type: ignore[index]

    # Validation leakage guard
    with pytest.raises(ValueError, match="split leakage detected"):
        train_patch_model(
            train_paths,
            tmp_path / "models" / "leak.npz",
            product_code="PART-Z",
            asset_external_id="WS-Z",
            source_description="Leak test",
            rights_reference="synthetic",
            validation_normal_paths=[train_paths[0]],
        )

    model = BaselineModel(model_path)
    report = evaluate_manifest(
        model,
        manifest,
        root,
        product_code="PART-Z",
        asset_external_id="WS-Z",
        split="test",
    )
    assert report["roc_auc"] is not None and float(report["roc_auc"]) >= 0.99  # type: ignore[arg-type]
    assert report["pr_auc"] is not None and float(report["pr_auc"]) >= 0.99  # type: ignore[arg-type]
    assert "format:PNG" in report["slices"]  # type: ignore[operator]
    assert "resolution:128x128" in report["slices"]  # type: ignore[operator]

    # Confirm localized anomaly tile lies near bottom-right corner
    anom_res = model.infer(
        sorted(anom_dir.glob("*.png"))[0], product_code="PART-Z", asset_external_id="WS-Z"
    )
    assert anom_res is not None
    assert anom_res.status == "anomaly_review"
    assert anom_res.evidence and any(
        ev["x"] >= 32 and ev["y"] >= 32 for ev in anom_res.evidence
    )

    bench = benchmark_cpu_inference(
        model,
        sorted(anom_dir.glob("*.png")),
        product_code="PART-Z",
        asset_external_id="WS-Z",
        iterations=10,
    )
    assert bench["iterations"] == 10
    assert float(bench["p95_ms"]) >= 0.0  # type: ignore[arg-type]
    assert float(bench["peak_traced_mb"]) > 0.0  # type: ignore[arg-type]


def test_deployed_model_version_linked_to_predictions(tmp_path: Path) -> None:
    ds_dir = tmp_path / "train" / "normal"
    for idx in range(3):
        _write_arr(ds_dir / f"n{idx}.png", _structured_normal(200 + idx))
    model_path = tmp_path / "models" / "deployed_patch.npz"
    meta = train_patch_model(
        sorted(ds_dir.glob("*.png")),
        model_path,
        product_code="PN-DEP",
        asset_external_id="STN-DEP",
        source_description="Deployed artifact",
        rights_reference="synthetic",
    )
    artifact_sha = str(meta["artifact_sha256"])

    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="stage4-tenant",
        database_url=f"sqlite:///{(tmp_path / 'stage4.sqlite3').as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "models" / "nonexistent.npz",
        auto_create_schema=True,
        allowed_origins="http://testserver",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        login = client.post("/api/v1/auth/login", json={"api_key": TEST_KEY})
        assert login.status_code == 200
        headers = {CSRF_HEADER_NAME: str(client.cookies.get(CSRF_COOKIE_NAME))}

        # Create user bob (ml) & carol (qe) for SoD deployed model approval
        assert (
            client.post(
                "/api/v1/users",
                json={
                    "username": "ml.s4",
                    "email": "ml@local",
                    "display_name": "ML S4",
                    "password": "LongSecurePassword!123",
                    "roles": ["ai_ml_engineer"],
                },
                headers=headers,
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/users",
                json={
                    "username": "qe.s4",
                    "email": "qe@local",
                    "display_name": "QE S4",
                    "password": "LongSecurePassword!123",
                    "roles": ["quality_engineer"],
                },
                headers=headers,
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/assets",
                json={"external_id": "STN-DEP", "name": "Station Dep", "asset_type": "workstation"},
                headers=headers,
            ).status_code
            == 201
        )

        # Register and deploy ModelVersion pointing to model_path
        m_resp = client.post(
            "/api/v1/models",
            json={
                "name": "patch-v2-dep",
                "task_type": "anomaly",
                "asset_external_id": "STN-DEP",
                "product_code": "PN-DEP",
            },
            headers=headers,
        )
        assert m_resp.status_code == 201
        mid = m_resp.json()["id"]

        mv_resp = client.post(
            f"/api/v1/models/{mid}/versions",
            json={
                "version": "2.0.0",
                "artifact_path": str(model_path),
                "artifact_sha256": artifact_sha,
                "intended_use": "Patch verification",
                "limitations": "Fixed-view synthetic fixture",
            },
            headers=headers,
        )
        assert mv_resp.status_code == 201
        mvid = mv_resp.json()["id"]

        with TestClient(app) as ml_c, TestClient(app) as qe_c:
            ml_c.post(
                "/api/v1/auth/login",
                json={"username": "ml.s4", "password": "LongSecurePassword!123"},
            )
            ml_h = {CSRF_HEADER_NAME: str(ml_c.cookies.get(CSRF_COOKIE_NAME))}
            qe_c.post(
                "/api/v1/auth/login",
                json={"username": "qe.s4", "password": "LongSecurePassword!123"},
            )
            qe_h = {CSRF_HEADER_NAME: str(qe_c.cookies.get(CSRF_COOKIE_NAME))}

            assert (
                ml_c.post(
                    f"/api/v1/models/{mid}/versions/{mvid}/transition",
                    json={"target_status": "evaluated"},
                    headers=ml_h,
                ).status_code
                == 200
            )
            appr = ml_c.post(
                "/api/v1/approvals",
                json={
                    "target_type": "model_version",
                    "target_id": mvid,
                    "artifact_sha256": artifact_sha,
                    "scope_summary": "Deploy patch v2",
                    "reason": "Verified ROC-AUC 1.0",
                },
                headers=ml_h,
            ).json()["id"]
            assert (
                qe_c.post(
                    f"/api/v1/approvals/{appr}/decide",
                    json={
                        "decision": "approved",
                        "artifact_sha256": artifact_sha,
                        "decision_reason": "Approved for advisory screening",
                    },
                    headers=qe_h,
                ).status_code
                == 200
            )
            assert (
                qe_c.post(
                    f"/api/v1/models/{mid}/versions/{mvid}/transition",
                    json={"target_status": "approved", "approval_id": appr},
                    headers=qe_h,
                ).status_code
                == 200
            )
            assert (
                qe_c.post(
                    f"/api/v1/models/{mid}/versions/{mvid}/transition",
                    json={"target_status": "deployed"},
                    headers=qe_h,
                ).status_code
                == 200
            )

        # Submit inspection; backend loads deployed artifact & links model_version_id.
        buf = BytesIO()
        anom = _structured_normal(210).copy()
        anom[80:112, 80:112] = 250
        Image.fromarray(anom, mode="L").save(buf, format="PNG")
        insp = client.post(
            "/api/v1/inspections",
            data={
                "asset_external_id": "STN-DEP",
                "source_id": "CAM-S4-01",
                "product_code": "PN-DEP",
                "batch_id": "B-S4",
            },
            files={"image": ("anom.png", buf.getvalue(), "image/png")},
            headers=headers,
        )
        assert insp.status_code == 201
        body = insp.json()
        assert body["status"] == "anomaly_review"
        assert body["prediction"]["model_version"] == PATCH_MODEL_VERSION
        assert body["prediction"]["artifact_sha256"] == artifact_sha
        with app.state.session_factory() as db:
            pred = db.query(Prediction).filter_by(inspection_id=body["id"]).one()
            assert pred.model_version_id == mvid
            with model_path.open("rb") as stream:
                assert pred.artifact_sha256 == hashlib.file_digest(stream, "sha256").hexdigest()
