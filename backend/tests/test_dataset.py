from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from forgesight.ml.dataset import DatasetValidationError, validate_dataset
from forgesight.ml.evaluation import binary_auc, wilson_interval


def write_image(path: Path, pixels: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(pixels.astype(np.uint8), mode="L").save(path, format="PNG")


def test_dataset_manifest_captures_provenance_and_split_counts(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    write_image(root / "train" / "normal" / "n1.png", np.full((16, 16), 100))
    write_image(root / "train" / "normal" / "n2.png", np.full((16, 16), 105))
    write_image(root / "test" / "normal" / "n3.png", np.full((16, 16), 101))
    write_image(root / "test" / "anomaly" / "a1.png", np.full((16, 16), 220))
    manifest = tmp_path / "out" / "manifest.csv"
    summary = validate_dataset(
        root,
        rights_reference="synthetic unit fixture",
        manifest_path=manifest,
        dataset_name="Synthetic test set",
        source_url="local://pytest-fixtures",
        dataset_version="test-1",
        license_id="synthetic",
        acquisition_date="2026-12-10",
    )
    assert summary["valid"] is True
    assert summary["image_count"] == 4
    assert summary["split_counts"] == {"test": 2, "train": 2}
    assert "sha256" in manifest.read_text(encoding="utf-8")
    assert "synthetic unit fixture" in manifest.read_text(encoding="utf-8")


def test_dataset_validation_rejects_exact_duplicates_across_splits(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    same = np.full((16, 16), 100)
    write_image(root / "train" / "normal" / "n1.png", same)
    write_image(root / "test" / "normal" / "n2.png", same)
    write_image(root / "test" / "anomaly" / "a1.png", np.full((16, 16), 220))
    with pytest.raises(DatasetValidationError, match="duplicate crosses dataset splits"):
        validate_dataset(
            root,
            rights_reference="synthetic test",
            manifest_path=tmp_path / "manifest.csv",
            dataset_name="Synthetic test set",
            source_url="local://pytest-fixtures",
            dataset_version="test-1",
            license_id="synthetic",
            acquisition_date="2026-12-10",
        )


def test_binary_auc_handles_ranking_and_tied_scores() -> None:
    assert binary_auc([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]) == 1.0
    assert binary_auc([0, 1], [0.5, 0.5]) == 0.5
    assert binary_auc([0, 0], [0.2, 0.4]) is None
    interval = wilson_interval(8, 10)
    assert interval is not None and interval[0] < 0.8 < interval[1]
    assert wilson_interval(0, 0) is None
