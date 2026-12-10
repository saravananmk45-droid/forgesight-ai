"""Dataset integrity manifest for a documented directory layout."""

import csv
import hashlib
from datetime import date
from pathlib import Path
from typing import TypedDict

from PIL import Image, UnidentifiedImageError

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
SPLIT_LABELS = {
    ("train", "normal"),
    ("train", "good"),
    ("validation", "normal"),
    ("validation", "good"),
    ("test", "normal"),
    ("test", "good"),
    ("test", "anomaly"),
    ("test", "defect"),
}


class DatasetRecord(TypedDict):
    relative_path: str
    split: str
    label: str
    sha256: str
    width: int
    height: int
    format: str
    bytes: int
    rights_reference: str
    dataset_name: str
    source_url: str
    dataset_version: str
    license_id: str
    acquisition_date: str


class DatasetValidationSummary(TypedDict):
    image_count: int
    normal_count: int
    anomaly_count: int
    split_counts: dict[str, int]
    manifest: str
    dataset_name: str
    source_url: str
    dataset_version: str
    license_id: str
    acquisition_date: str
    errors: list[str]
    valid: bool


def validate_dataset(
    root: Path,
    *,
    rights_reference: str,
    manifest_path: Path,
    dataset_name: str,
    source_url: str,
    dataset_version: str,
    license_id: str,
    acquisition_date: str,
) -> DatasetValidationSummary:
    if not root.is_dir():
        raise ValueError(f"Dataset directory does not exist: {root}")
    if not rights_reference.strip():
        raise ValueError("A rights/provenance reference is required")
    if not all(value.strip() for value in (dataset_name, source_url, dataset_version, license_id)):
        raise ValueError("Dataset name, source URL, version, and license identifier are required")
    try:
        date.fromisoformat(acquisition_date)
    except ValueError as exc:
        raise ValueError("Acquisition date must use YYYY-MM-DD") from exc
    records: list[DatasetRecord] = []
    hashes: dict[str, str] = {}
    errors: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        relative = path.relative_to(root)
        if len(relative.parts) < 3:
            errors.append(f"Image is outside split/label folders: {relative.as_posix()}")
            continue
        split, label = relative.parts[0].lower(), relative.parts[1].lower()
        if (split, label) not in SPLIT_LABELS:
            errors.append(f"Unsupported split/label path: {relative.as_posix()}")
            continue
        try:
            with Image.open(path) as opened:
                opened.verify()
            with Image.open(path) as opened:
                width, height = opened.size
                image_format = opened.format or "unknown"
                if width < 1 or height < 1 or width * height > 20_000_000:
                    errors.append(f"Unsupported dimensions {width}x{height}: {relative.as_posix()}")
                    continue
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            errors.append(f"Invalid image {relative.as_posix()}: {exc.__class__.__name__}")
            continue
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        prior = hashes.get(digest)
        if prior is not None and prior.split("/", maxsplit=1)[0] != split:
            errors.append(
                f"Exact duplicate crosses dataset splits: {prior} and {relative.as_posix()}"
            )
        else:
            hashes[digest] = relative.as_posix()
        records.append(
            {
                "relative_path": relative.as_posix(),
                "split": split,
                "label": "normal" if label in {"normal", "good"} else "anomaly",
                "sha256": digest,
                "width": width,
                "height": height,
                "format": image_format,
                "bytes": path.stat().st_size,
                "rights_reference": rights_reference.strip(),
                "dataset_name": dataset_name.strip(),
                "source_url": source_url.strip(),
                "dataset_version": dataset_version.strip(),
                "license_id": license_id.strip(),
                "acquisition_date": acquisition_date,
            }
        )
    splits = {record["split"] for record in records}
    labels = {record["label"] for record in records}
    if not records:
        errors.append("No supported image files were found")
    if "train" not in splits:
        errors.append("A train split is required")
    if "test" not in splits:
        errors.append("A held-out test split is required")
    if "normal" not in labels or "anomaly" not in labels:
        errors.append("Both normal and anomaly labels are required somewhere in the dataset")
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "relative_path",
        "split",
        "label",
        "sha256",
        "width",
        "height",
        "format",
        "bytes",
        "rights_reference",
        "dataset_name",
        "source_url",
        "dataset_version",
        "license_id",
        "acquisition_date",
    ]
    with manifest_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)
    split_counts = {
        split: sum(record["split"] == split for record in records) for split in sorted(splits)
    }
    summary: DatasetValidationSummary = {
        "image_count": len(records),
        "normal_count": sum(record["label"] == "normal" for record in records),
        "anomaly_count": sum(record["label"] == "anomaly" for record in records),
        "split_counts": split_counts,
        "manifest": str(manifest_path),
        "dataset_name": dataset_name.strip(),
        "source_url": source_url.strip(),
        "dataset_version": dataset_version.strip(),
        "license_id": license_id.strip(),
        "acquisition_date": acquisition_date,
        "errors": errors,
        "valid": not errors,
    }
    if errors:
        raise DatasetValidationError(summary)
    return summary


class DatasetValidationError(ValueError):
    def __init__(self, summary: DatasetValidationSummary) -> None:
        self.summary = summary
        super().__init__("Dataset validation failed: " + "; ".join(summary["errors"]))
