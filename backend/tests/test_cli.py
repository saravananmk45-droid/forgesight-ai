import json
import sqlite3
import zipfile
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


def test_cli_requires_explicit_rights_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        "sys.argv",
        [
            "forgesight", "dataset-validate",
            "--dataset-dir", str(tmp_path / "dataset"),
            "--manifest", str(tmp_path / "manifest.csv"),
            "--rights-reference", "fixture rights record",
            "--dataset-name", "Synthetic CLI test",
            "--source-url", "local://pytest",
            "--dataset-version", "test-1",
            "--license-id", "synthetic",
            "--acquisition-date", "2026-12-10",
        ],
    )
    with pytest.raises(SystemExit):
        main()
    assert "pass --rights-reviewed only after review" in capsys.readouterr().err


def test_cli_rejects_held_out_images_as_training_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held_out_dir = tmp_path / "dataset" / "test" / "normal"
    held_out_dir.mkdir(parents=True)
    monkeypatch.setattr(
        "sys.argv",
        [
            "forgesight", "train-baseline",
            "--input-dir", str(held_out_dir),
            "--model-path", str(tmp_path / "model.npz"),
            "--product-code", "PART-A",
            "--asset-id", "WS-01",
            "--source-description", "Synthetic CLI fixture",
            "--rights-reference", "Fixture rights record",
            "--dataset-name", "Synthetic CLI test",
            "--source-url", "local://pytest",
            "--dataset-version", "test-1",
            "--license-id", "synthetic",
            "--acquisition-date", "2026-12-10",
            "--rights-reviewed",
        ],
    )
    with pytest.raises(SystemExit):
        main()
    assert "held-out data must not be used for fitting" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("populate_splits", "expected_message"),
    [
        (True, "No compatible model is available"),
        (False, "Evaluation needs at least one normal and one anomalous image"),
    ],
    ids=["missing-model", "empty-evaluation-split"],
)
def test_evaluate_cli_reports_invalid_inputs_without_writing_a_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    populate_splits: bool,
    expected_message: str,
) -> None:
    normal_dir = tmp_path / "test" / "normal"
    anomaly_dir = tmp_path / "test" / "anomaly"
    if populate_splits:
        write_image(normal_dir / "normal.png", 100)
        write_image(anomaly_dir / "anomaly.png", 220)
    else:
        normal_dir.mkdir(parents=True)
        anomaly_dir.mkdir(parents=True)
    report = tmp_path / "evaluation.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "forgesight", "evaluate-baseline",
            "--model-path", str(tmp_path / "missing-model.npz"),
            "--normal-dir", str(normal_dir),
            "--anomaly-dir", str(anomaly_dir),
            "--product-code", "PART-A",
            "--asset-id", "WS-01",
            "--rights-reference", "synthetic test fixture",
            "--dataset-name", "Synthetic CLI failure fixture",
            "--source-url", "local://pytest",
            "--dataset-version", "test-1",
            "--license-id", "synthetic",
            "--acquisition-date", "2026-12-10",
            "--rights-reviewed",
            "--output", str(report),
        ],
    )
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert expected_message in capsys.readouterr().err
    assert not report.exists()


def test_local_backup_cli_verifies_and_restores_database_and_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    storage = tmp_path / "storage"
    storage.mkdir()
    database = storage / "forgesight.db"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE backup_fixture (value TEXT NOT NULL)")
        connection.execute("INSERT INTO backup_fixture VALUES ('test-only')")
    media = storage / "tenants" / "fixture" / "inspection.png"
    media.parent.mkdir(parents=True)
    media.write_bytes(b"synthetic test image bytes")
    archive = tmp_path / "backups" / "workspace.zip"

    monkeypatch.setattr(
        "sys.argv",
        [
            "forgesight", "backup-local",
            "--database-url", f"sqlite:///{database.as_posix()}",
            "--storage-path", str(storage),
            "--output", str(archive),
        ],
    )
    main()
    assert json.loads(capsys.readouterr().out)["format"] == "forgesight-local-workspace"

    monkeypatch.setattr(
        "sys.argv", ["forgesight", "verify-local-backup", "--archive", str(archive)]
    )
    main()
    assert json.loads(capsys.readouterr().out)["version"] == 1

    restored = tmp_path / "restored"
    monkeypatch.setattr(
        "sys.argv",
        [
            "forgesight", "restore-local-backup",
            "--archive", str(archive),
            "--target-dir", str(restored),
        ],
    )
    main()
    assert json.loads(capsys.readouterr().out)["restored_to"] == str(restored)
    with sqlite3.connect(restored / "forgesight.db") as connection:
        assert connection.execute("SELECT value FROM backup_fixture").fetchone() == ("test-only",)
    assert (restored / "storage" / "tenants" / "fixture" / "inspection.png").read_bytes() == (
        b"synthetic test image bytes"
    )
    assert not (restored / "storage" / "forgesight.db").exists()


def test_local_backup_verification_rejects_modified_archive_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = tmp_path / "storage"
    storage.mkdir()
    database = storage / "forgesight.db"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE backup_fixture (value TEXT)")
    (storage / "image.bin").write_bytes(b"original")
    archive_path = tmp_path / "workspace.zip"
    monkeypatch.setattr(
        "sys.argv",
        [
            "forgesight", "backup-local",
            "--database-url", f"sqlite:///{database.as_posix()}",
            "--storage-path", str(storage),
            "--output", str(archive_path),
        ],
    )
    main()
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(archive_path) as source, zipfile.ZipFile(tampered, "w") as target:
        for item in source.infolist():
            payload = source.read(item.filename)
            if item.filename == "storage/image.bin":
                payload = b"tampered"
            target.writestr(item.filename, payload)

    monkeypatch.setattr(
        "sys.argv", ["forgesight", "verify-local-backup", "--archive", str(tampered)]
    )
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


def test_local_backup_refuses_output_inside_not_yet_created_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "source.db"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE backup_fixture (value TEXT)")
    storage = tmp_path / "not-created" / "storage"
    monkeypatch.setattr(
        "sys.argv",
        [
            "forgesight", "backup-local",
            "--database-url", f"sqlite:///{database.as_posix()}",
            "--storage-path", str(storage),
            "--output", str(storage / "backup.zip"),
        ],
    )
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "outside STORAGE_PATH" in capsys.readouterr().err
    assert not storage.exists()
