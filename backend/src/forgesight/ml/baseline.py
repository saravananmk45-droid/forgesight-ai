"""Fixed-view statistical and calibrated CPU patch-feature anomaly baselines.

Models in this module require aligned, fixed-view captures scoped to one workstation
and product. Outputs are strictly advisory research baselines for human review.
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
PATCH_MODEL_VERSION = "patch-stat-cpu-v2"
INPUT_SIZE = (64, 64)
TILE_SIZE = 8
PATCH_INPUT_SIZE = (128, 128)
PATCH_TILE_SIZE = 16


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


def patch_feature_descriptors(path: Path) -> np.ndarray:
    """Extract 8x8 patch grid of [mean_luma, std_luma, edge_grad] (shape 8x8x3)."""
    with Image.open(path) as opened:
        gray = (
            ImageOps.exif_transpose(opened)
            .convert("L")
            .resize(PATCH_INPUT_SIZE, Image.Resampling.BILINEAR)
        )
        arr = np.asarray(gray, dtype=np.float32) / 255.0
    gx = np.abs(np.diff(arr, axis=1, prepend=arr[:, :1]))
    gy = np.abs(np.diff(arr, axis=0, prepend=arr[:1, :]))
    grad = 0.5 * (gx + gy)
    grid_rows = PATCH_INPUT_SIZE[1] // PATCH_TILE_SIZE
    grid_cols = PATCH_INPUT_SIZE[0] // PATCH_TILE_SIZE
    descriptors = np.zeros((grid_rows, grid_cols, 3), dtype=np.float32)
    for row_idx in range(grid_rows):
        y0 = row_idx * PATCH_TILE_SIZE
        y1 = y0 + PATCH_TILE_SIZE
        for col_idx in range(grid_cols):
            x0 = col_idx * PATCH_TILE_SIZE
            x1 = x0 + PATCH_TILE_SIZE
            tile = arr[y0:y1, x0:x1]
            tgrad = grad[y0:y1, x0:x1]
            descriptors[row_idx, col_idx, 0] = float(np.mean(tile))
            descriptors[row_idx, col_idx, 1] = float(np.std(tile))
            descriptors[row_idx, col_idx, 2] = float(np.mean(tgrad))
    return descriptors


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


def _patch_tile_scores(
    descriptors: np.ndarray, patch_center: np.ndarray, patch_scale: np.ndarray
) -> np.ndarray:
    z_scores = np.abs(descriptors - patch_center) / np.maximum(patch_scale, 0.015)
    # Collapse [luma, std, grad] feature channels with RMS norm per patch.
    return np.asarray(np.sqrt(np.mean(z_scores**2, axis=-1)), dtype=np.float64)


def train_patch_model(
    train_normal_paths: list[Path],
    model_path: Path,
    *,
    product_code: str,
    asset_external_id: str,
    source_description: str,
    rights_reference: str,
    validation_normal_paths: list[Path] | None = None,
    target_fpr: float = 0.05,
    dataset_provenance: dict[str, str] | None = None,
) -> dict[str, object]:
    """Fit a CPU patch-feature anomaly model and optionally calibrate threshold on validation."""
    if len(train_normal_paths) < 2:
        raise ValueError("At least two authorized normal training images are required")
    if not product_code.strip() or not asset_external_id.strip() or not rights_reference.strip():
        raise ValueError("Product, asset scope, and rights reference are required")
    if not 0.0 < target_fpr < 0.5:
        raise ValueError("target_fpr must lie in (0, 0.5)")

    train_hashes: list[str] = []
    for path in train_normal_paths:
        with path.open("rb") as stream:
            train_hashes.append(hashlib.file_digest(stream, "sha256").hexdigest())
    train_hash_set = set(train_hashes)

    if validation_normal_paths:
        for val_path in validation_normal_paths:
            with val_path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() in train_hash_set:
                    raise ValueError(
                        "Validation image duplicates a training image; split leakage detected"
                    )

    stack = np.stack([patch_feature_descriptors(path) for path in train_normal_paths])
    patch_center = np.median(stack, axis=0).astype(np.float32)
    patch_scale = (np.median(np.abs(stack - patch_center), axis=0) * 1.4826).astype(np.float32)

    threshold = 0.35
    calibration_info: dict[str, object] = {
        "calibrated": False,
        "target_fpr": target_fpr,
        "validation_count": 0,
    }
    if validation_normal_paths:
        val_scores: list[float] = []
        for val_path in validation_normal_paths:
            desc = patch_feature_descriptors(val_path)
            tscores = _patch_tile_scores(desc, patch_center, patch_scale)
            top3 = np.sort(tscores.flatten())[-3:]
            raw = float(np.mean(top3))
            val_scores.append(float(np.clip(raw / 6.0, 0.0, 1.0)))
        quantile_score = float(np.quantile(val_scores, max(0.0, min(1.0, 1.0 - target_fpr))))
        threshold = round(float(np.clip(max(quantile_score * 1.05, 0.12), 0.12, 0.85)), 6)
        calibration_info = {
            "calibrated": True,
            "target_fpr": target_fpr,
            "validation_count": len(val_scores),
            "validation_quantile_score": round(quantile_score, 6),
        }

    training_manifest_digest = hashlib.sha256("\n".join(train_hashes).encode("ascii")).hexdigest()
    model_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_model = model_path.with_name(model_path.name + ".tmp")
    with tmp_model.open("wb") as stream:
        np.savez_compressed(stream, patch_center=patch_center, patch_scale=patch_scale)
    with tmp_model.open("rb") as stream:
        artifact_digest = hashlib.file_digest(stream, "sha256").hexdigest()

    metadata = {
        "model_version": PATCH_MODEL_VERSION,
        "artifact_sha256": artifact_digest,
        "product_code": product_code.strip(),
        "asset_external_id": asset_external_id.strip(),
        "source_description": source_description.strip(),
        "rights_reference": rights_reference.strip(),
        "training_image_count": len(train_normal_paths),
        "training_image_sha256": train_hashes,
        "training_manifest_sha256": training_manifest_digest,
        "dataset_provenance": dataset_provenance
        or {
            "name": source_description.strip(),
            "source_url": "not supplied",
            "version": "not supplied",
            "license_id": "not supplied",
            "acquisition_date": "not supplied",
        },
        "input_size": list(PATCH_INPUT_SIZE),
        "threshold": threshold,
        "calibration": calibration_info,
        "intended_use": (
            "Calibrated CPU patch-feature anomaly baseline; advisory human review only."
        ),
    }
    tmp_meta = model_path.with_suffix(".json.tmp")
    tmp_meta.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    tmp_model.replace(model_path)
    tmp_meta.replace(model_path.with_suffix(".json"))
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
        raw_threshold = metadata.get("threshold", 0.35)
        threshold = float(raw_threshold) if isinstance(raw_threshold, (float, int)) else 0.35
        model_version = str(metadata.get("model_version", MODEL_VERSION))

        if model_version == PATCH_MODEL_VERSION:
            descriptors = patch_feature_descriptors(image_path)
            with np.load(self.model_path, allow_pickle=False) as data:
                patch_center = data["patch_center"]
                patch_scale = data["patch_scale"]
            tscores = _patch_tile_scores(descriptors, patch_center, patch_scale)
            grid_rows, grid_cols = tscores.shape
            tile_scores: list[tuple[float, int, int]] = []
            for row_idx in range(grid_rows):
                for col_idx in range(grid_cols):
                    tile_scores.append((float(tscores[row_idx, col_idx]), col_idx * 8, row_idx * 8))
            top_regions = sorted(tile_scores, reverse=True)[:3]
            score = float(
                np.clip(
                    (sum(item[0] for item in top_regions) / max(len(top_regions), 1)) / 6.0,
                    0.0,
                    1.0,
                )
            )
            evidence: list[dict[str, int | float]] = []
            for value, left, top in top_regions:
                norm_val = min(1.0, value / 6.0)
                if norm_val > 0.05:
                    evidence.append(
                        {
                            "x": left,
                            "y": top,
                            "width": TILE_SIZE,
                            "height": TILE_SIZE,
                            "score": round(norm_val, 5),
                        }
                    )
            latency_ms = max(0, int((time.perf_counter() - start) * 1000))
            return InferenceResult(
                status="anomaly_review" if score >= threshold else "normal_pattern_review",
                model_version=PATCH_MODEL_VERSION,
                score=round(score, 6),
                threshold=threshold,
                evidence=evidence,
                latency_ms=latency_ms,
            )

        features = image_features(image_path)
        with np.load(self.model_path, allow_pickle=False) as data:
            center = data["center"]
            spread = data["spread"]
        deviation = np.maximum(np.abs(features - center) - (spread * 3.0 + 0.025), 0.0)
        evidence = []
        v1_tiles = []
        for top in range(0, INPUT_SIZE[1], TILE_SIZE):
            for left in range(0, INPUT_SIZE[0], TILE_SIZE):
                block = deviation[top : top + TILE_SIZE, left : left + TILE_SIZE]
                v1_tiles.append((float(block.mean()), left, top))
        top_regions = sorted(v1_tiles, reverse=True)[:3]
        score = float(
            np.clip(
                (sum(item[0] for item in top_regions) / max(len(top_regions), 1)) / 0.08, 0.0, 1.0
            )
        )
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
