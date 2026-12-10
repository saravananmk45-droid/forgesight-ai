import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from forgesight.cli import main


def write_image(path: Path, value: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.full((64, 64), value, dtype=np.uint8), mode="L").save(path)


def test_dataset_train_and_evaluate_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dataset = tmp_path / "dataset"
    write_image(dataset / "train" / "normal" / "n1.png", 100)
    write_image(dataset / "train" / "normal" / "n2.png", 102)
    write_image(dataset / "test" / "normal" / "n3.png", 101)
    write_image(dataset / "test" / "anomaly" / "a1.png", 220)
    provenance = [
        "--dataset-name",
        "Synthetic CLI test",
        "--source-url",
        "local://pytest",
        "--dataset-version",
        "test-1",
        "--license-id",
        "synthetic",
        "--acquisition-date",
        "2026-12-10",
        "--rights-reviewed",
    ]

    manifest = tmp_path / "manifest.csv"
    monkeypatch.setattr(
        "sys.argv",
        [
            "forgesight",
            "dataset-validate",
            "--dataset-dir",
            str(dataset),
            "--manifest",
            str(manifest),
            "--rights-reference",
            "synthetic test fixture",
            *provenance,
        ],
    )
    main()
    assert "synthetic test fixture" in manifest.read_text(encoding="utf-8")

    model = tmp_path / "model.npz"
    monkeypatch.setattr(
        "sys.argv",
        [
            "forgesight",
            "train-baseline",
            "--input-dir",
            str(dataset / "train" / "normal"),
            "--model-path",
            str(model),
            "--product-code",
            "PART-A",
            "--asset-id",
            "WS-01",
            "--source-description",
            "Synthetic CLI fixture",
            "--rights-reference",
            "synthetic test fixture",
            *provenance[:-1],
            "--rights-reviewed",
        ],
    )
    main()
    assert model.is_file()
    assert (
        json.loads(model.with_suffix(".json").read_text(encoding="utf-8"))["dataset_provenance"][
            "license_id"
        ]
        == "synthetic"
    )

    report = tmp_path / "evaluation.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "forgesight",
            "evaluate-baseline",
            "--model-path",
            str(model),
            "--normal-dir",
            str(dataset / "test" / "normal"),
            "--anomaly-dir",
            str(dataset / "test" / "anomaly"),
            "--product-code",
            "PART-A",
            "--asset-id",
            "WS-01",
            "--rights-reference",
            "synthetic test fixture",
            *provenance[:-1],
            "--rights-reviewed",
            "--output",
            str(report),
        ],
    )
    main()
    results = json.loads(report.read_text(encoding="utf-8"))
    assert results["sample_count"] == 2
    assert results["dataset_provenance"]["name"] == "Synthetic CLI test"


def test_cli_requires_explicit_rights_review(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["forgesight", "dataset-validate"])
    with pytest.raises(SystemExit):
        main()
