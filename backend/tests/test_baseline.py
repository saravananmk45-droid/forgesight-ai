from pathlib import Path

import numpy as np
from PIL import Image

from forgesight.ml.baseline import BaselineModel, train_baseline
from forgesight.ml.evaluation import evaluate_folders


def save_gray(path: Path, pixels: np.ndarray) -> None:
    Image.fromarray(pixels.astype(np.uint8), mode="L").save(path)


def test_baseline_scores_reference_as_normal_and_local_change_for_review(tmp_path: Path) -> None:
    image_a = tmp_path / "normal-a.png"
    image_b = tmp_path / "normal-b.png"
    changed = tmp_path / "changed.png"
    base = np.full((64, 64), 120, dtype=np.uint8)
    save_gray(image_a, base)
    save_gray(image_b, base)
    changed_pixels = base.copy()
    changed_pixels[16:32, 16:32] = 240
    save_gray(changed, changed_pixels)
    model_path = tmp_path / "model.npz"
    train_baseline(
        [image_a, image_b],
        model_path,
        product_code="P1",
        asset_external_id="WS1",
        source_description="synthetic unit-test fixtures",
        rights_reference="synthetic generated test data",
    )
    model = BaselineModel(model_path)
    normal = model.infer(image_a, product_code="P1", asset_external_id="WS1")
    anomaly = model.infer(changed, product_code="P1", asset_external_id="WS1")
    assert normal is not None and normal.status == "normal_pattern_review"
    assert anomaly is not None and anomaly.status == "anomaly_review"
    assert anomaly.evidence
    assert model.infer(changed, product_code="P2", asset_external_id="WS1") is None


def test_training_requires_multiple_images_and_rights_reference(tmp_path: Path) -> None:
    one = tmp_path / "one.png"
    save_gray(one, np.zeros((64, 64), dtype=np.uint8))
    try:
        train_baseline(
            [one],
            tmp_path / "model.npz",
            product_code="P",
            asset_external_id="WS",
            source_description="synthetic",
            rights_reference="synthetic",
        )
    except ValueError as exc:
        assert "two" in str(exc)
    else:
        raise AssertionError("Expected minimum image count validation")


def test_modified_model_artifact_fails_closed(tmp_path: Path) -> None:
    normal_a = tmp_path / "normal-a.png"
    normal_b = tmp_path / "normal-b.png"
    pixels = np.full((64, 64), 120, dtype=np.uint8)
    save_gray(normal_a, pixels)
    save_gray(normal_b, pixels)
    model_path = tmp_path / "model.npz"
    train_baseline(
        [normal_a, normal_b],
        model_path,
        product_code="P1",
        asset_external_id="WS1",
        source_description="synthetic test fixtures",
        rights_reference="synthetic generated data",
    )
    with model_path.open("ab") as stream:
        stream.write(b"tampered")
    model = BaselineModel(model_path)
    assert model.metadata() is None
    assert model.infer(normal_a, product_code="P1", asset_external_id="WS1") is None


def test_evaluation_reports_held_out_metrics_and_uncertainty(tmp_path: Path) -> None:
    training = tmp_path / "training"
    normal_test = tmp_path / "test" / "normal"
    anomaly_test = tmp_path / "test" / "anomaly"
    training.mkdir()
    normal_test.mkdir(parents=True)
    anomaly_test.mkdir()
    normal = np.full((64, 64), 120, dtype=np.uint8)
    anomalous = normal.copy()
    anomalous[16:32, 16:32] = 240
    save_gray(training / "normal-a.png", normal)
    save_gray(training / "normal-b.png", normal)
    save_gray(normal_test / "normal-test.png", normal)
    save_gray(anomaly_test / "anomaly-test.png", anomalous)
    model_path = tmp_path / "model.npz"
    train_baseline(
        [training / "normal-a.png", training / "normal-b.png"],
        model_path,
        product_code="P1",
        asset_external_id="WS1",
        source_description="synthetic evaluation fixtures",
        rights_reference="synthetic generated test data",
    )
    report = evaluate_folders(
        BaselineModel(model_path),
        normal_test,
        anomaly_test,
        product_code="P1",
        asset_external_id="WS1",
    )
    assert report["sample_count"] == 2
    assert report["roc_auc"] == 1.0
    assert report["recall_ci_95"] is not None
    assert "Research benchmark only" in str(report["interpretation"])
