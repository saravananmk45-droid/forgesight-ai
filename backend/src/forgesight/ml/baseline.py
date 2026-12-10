"""Fixed-view grayscale deviation baseline for controlled M1 experiments.

This simple reference model assumes aligned, similarly lit images at one station
and product. It must not be used for safety or quality disposition.
"""

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import numpy as np
from PIL import Image, ImageOps

MODEL_VERSION = "fixed-view-mad-v1"
INPUT_SIZE = (64, 64)
TILE_SIZE = 8


@dataclass(frozen=True)
class InferenceResult:
    status: str
    model_version: str
    score: float
    threshold: float
    evidence: list[dict[str, int | float]]
    latency_ms: int


def image_features(path: Path) -> np.ndarray:
    with Image.open(path) as opened:
        normalized = (
            ImageOps.exif_transpose(opened)
            .convert("L")
            .resize(INPUT_SIZE, Image.Resampling.BILINEAR)
        )
        return np.asarray(normalized, dtype=np.float32) / 255.0


def train_baseline(
    image_paths: list[Path],
    model_path: Path,
    *,
    product_code: str,
    asset_external_id: str,
    source_description: str,
    rights_reference: str,
    dataset_provenance: dict[str, str] | None = None,
) -> dict[str, object]:
    if len(image_paths) < 2:
        raise ValueError("At least two authorized defect-free training images are required")
    if not product_code.strip() or not asset_external_id.strip() or not rights_reference.strip():
        raise ValueError("Product, asset scope, and rights reference are required")
    stack = np.stack([image_features(path) for path in image_paths])
    center = np.median(stack, axis=0).astype(np.float32)
    spread = (np.median(np.abs(stack - center), axis=0) * 1.4826).astype(np.float32)
    image_hashes = []
    for path in image_paths:
        with path.open("rb") as stream:
            image_hashes.append(hashlib.file_digest(stream, "sha256").hexdigest())
    training_manifest_digest = hashlib.sha256("\n".join(image_hashes).encode("ascii")).hexdigest()
    model_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_model = model_path.with_name(model_path.name + ".tmp")
    with temporary_model.open("wb") as stream:
        np.savez_compressed(stream, center=center, spread=spread)
    with temporary_model.open("rb") as stream:
        artifact_digest = hashlib.file_digest(stream, "sha256").hexdigest()
    metadata = {
        "model_version": MODEL_VERSION,
        "artifact_sha256": artifact_digest,
        "product_code": product_code.strip(),
        "asset_external_id": asset_external_id.strip(),
        "source_description": source_description.strip(),
        "rights_reference": rights_reference.strip(),
        "training_image_count": len(image_paths),
        "training_image_sha256": image_hashes,
        "training_manifest_sha256": training_manifest_digest,
        "dataset_provenance": dataset_provenance
        or {
            "name": source_description.strip(),
            "source_url": "not supplied for synthetic/test data",
            "version": "not supplied",
            "license_id": "not supplied",
            "acquisition_date": "not supplied",
        },
        "input_size": list(INPUT_SIZE),
        "threshold": 0.35,
        "intended_use": "fixed-view research baseline; human review only",
    }
    temporary_metadata = model_path.with_suffix(".json.tmp")
    temporary_metadata.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    temporary_model.replace(model_path)
    temporary_metadata.replace(model_path.with_suffix(".json"))
    return metadata


class BaselineModel:
    def __init__(self, model_path: Path) -> None:
        self.model_path = model_path
        self.metadata_path = model_path.with_suffix(".json")

    @property
    def available(self) -> bool:
        return self.model_path.is_file() and self.metadata_path.is_file()

    def metadata(self) -> dict[str, object] | None:
        if not self.available:
            return None
        try:
            value = json.loads(self.metadata_path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                return None
            metadata = cast(dict[str, object], value)
            expected_digest = metadata.get("artifact_sha256")
            with self.model_path.open("rb") as stream:
                actual_digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if not isinstance(expected_digest, str) or expected_digest != actual_digest:
                return None
            if not isinstance(metadata.get("product_code"), str) or not isinstance(
                metadata.get("asset_external_id"), str
            ):
                return None
            return metadata
        except (OSError, ValueError, json.JSONDecodeError):
            return None

    def infer(
        self, image_path: Path, *, product_code: str, asset_external_id: str
    ) -> InferenceResult | None:
        metadata = self.metadata()
        if metadata is None:
            return None
        if (
            metadata.get("product_code") != product_code
            or metadata.get("asset_external_id") != asset_external_id
        ):
            return None
        start = time.perf_counter()
        features = image_features(image_path)
        with np.load(self.model_path, allow_pickle=False) as data:
            center = data["center"]
            spread = data["spread"]
        deviation = np.maximum(np.abs(features - center) - (spread * 3.0 + 0.025), 0.0)
        evidence: list[dict[str, int | float]] = []
        tile_scores = []
        for top in range(0, INPUT_SIZE[1], TILE_SIZE):
            for left in range(0, INPUT_SIZE[0], TILE_SIZE):
                block = deviation[top : top + TILE_SIZE, left : left + TILE_SIZE]
                tile_scores.append((float(block.mean()), left, top))
        top_regions = sorted(tile_scores, reverse=True)[:3]
        score = float(
            np.clip(
                (sum(item[0] for item in top_regions) / max(len(top_regions), 1)) / 0.08, 0.0, 1.0
            )
        )
        raw_threshold = metadata.get("threshold", 0.35)
        threshold = float(raw_threshold) if isinstance(raw_threshold, (float, int)) else 0.35
        for value, left, top in top_regions:
            if value > 0:
                evidence.append(
                    {
                        "x": left,
                        "y": top,
                        "width": TILE_SIZE,
                        "height": TILE_SIZE,
                        "score": round(value, 5),
                    }
                )
        latency_ms = max(0, int((time.perf_counter() - start) * 1000))
        return InferenceResult(
            status="anomaly_review" if score >= threshold else "normal_pattern_review",
            model_version=MODEL_VERSION,
            score=round(score, 6),
            threshold=threshold,
            evidence=evidence,
            latency_ms=latency_ms,
        )
