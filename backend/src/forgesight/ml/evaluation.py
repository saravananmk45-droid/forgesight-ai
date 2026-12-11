"""Binary, slice-wise, leakage-guarded, and CPU latency evaluation helpers."""

import csv
import time
import tracemalloc
from collections import defaultdict
from pathlib import Path

import numpy as np

from forgesight.ml.baseline import BaselineModel


def binary_auc(labels: list[int], scores: list[float]) -> float | None:
    positives = sum(labels)
    negatives = len(labels) - positives
    if positives == 0 or negatives == 0:
        return None
    order = np.argsort(np.asarray(scores, dtype=np.float64), kind="stable")
    ranks = np.empty(len(scores), dtype=np.float64)
    sorted_scores = np.asarray(scores, dtype=np.float64)[order]
    index = 0
    while index < len(order):
        end = index + 1
        while end < len(order) and sorted_scores[end] == sorted_scores[index]:
            end += 1
        ranks[order[index:end]] = (index + 1 + end) / 2.0
        index = end
    positive_rank_sum = sum(ranks[position] for position, label in enumerate(labels) if label == 1)
    return float((positive_rank_sum - positives * (positives + 1) / 2) / (positives * negatives))


def average_precision(labels: list[int], scores: list[float]) -> float | None:
    positives = sum(labels)
    if positives == 0:
        return None
    paired = sorted(zip(scores, labels, strict=True), key=lambda item: (-item[0], item[1]))
    tp = 0
    ap = 0.0
    for idx, (_, label) in enumerate(paired, start=1):
        if label == 1:
            tp += 1
            ap += tp / idx
    return float(ap / positives)


def wilson_interval(successes: int, total: int, z: float = 1.96) -> list[float] | None:
    if total <= 0:
        return None
    proportion = successes / total
    denominator = 1 + z**2 / total
    center = (proportion + z**2 / (2 * total)) / denominator
    margin = (
        z * ((proportion * (1 - proportion) / total + z**2 / (4 * total**2)) ** 0.5) / denominator
    )
    return [max(0.0, center - margin), min(1.0, center + margin)]


def _compute_classification_metrics(
    labels: list[int], scores: list[float], threshold: float
) -> dict[str, object]:
    predicted = [int(score >= threshold) for score in scores]
    tp = sum(actual == 1 and guess == 1 for actual, guess in zip(labels, predicted, strict=True))
    fp = sum(actual == 0 and guess == 1 for actual, guess in zip(labels, predicted, strict=True))
    tn = sum(actual == 0 and guess == 0 for actual, guess in zip(labels, predicted, strict=True))
    fn = sum(actual == 1 and guess == 0 for actual, guess in zip(labels, predicted, strict=True))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return {
        "sample_count": len(labels),
        "normal_count": sum(label == 0 for label in labels),
        "anomaly_count": sum(label == 1 for label in labels),
        "threshold": threshold,
        "true_positive": tp,
        "false_positive": fp,
        "true_negative": tn,
        "false_negative": fn,
        "precision": precision,
        "precision_ci_95": wilson_interval(tp, tp + fp),
        "recall": recall,
        "recall_ci_95": wilson_interval(tp, tp + fn),
        "f1": f1,
        "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
        "false_positive_rate_ci_95": wilson_interval(fp, fp + tn),
        "false_negative_rate": fn / (fn + tp) if fn + tp else 0.0,
        "false_negative_rate_ci_95": wilson_interval(fn, fn + tp),
        "roc_auc": binary_auc(labels, scores),
        "pr_auc": average_precision(labels, scores),
    }


def evaluate_folders(
    model: BaselineModel,
    normal_dir: Path,
    anomaly_dir: Path,
    *,
    product_code: str,
    asset_external_id: str,
) -> dict[str, object]:
    normal_paths = sorted(path for path in normal_dir.iterdir() if path.is_file())
    anomaly_paths = sorted(path for path in anomaly_dir.iterdir() if path.is_file())
    if not normal_paths or not anomaly_paths:
        raise ValueError("Evaluation needs at least one normal and one anomalous image")
    labels: list[int] = []
    scores: list[float] = []
    for label, paths in ((0, normal_paths), (1, anomaly_paths)):
        for path in paths:
            result = model.infer(
                path, product_code=product_code, asset_external_id=asset_external_id
            )
            if result is None:
                raise ValueError(
                    "No compatible model is available for the requested product and asset"
                )
            labels.append(label)
            scores.append(result.score)
    metadata = model.metadata() or {}
    raw_threshold = metadata.get("threshold", 0.35)
    threshold = float(raw_threshold) if isinstance(raw_threshold, (float, int)) else 0.35
    metrics = _compute_classification_metrics(labels, scores, threshold)
    metrics["model_version"] = str(metadata.get("model_version", "unknown"))
    metrics["scope"] = f"product={product_code};asset={asset_external_id}"
    metrics["interpretation"] = (
        "Research benchmark only; not factory performance or quality disposition."
    )
    return metrics


def evaluate_manifest(
    model: BaselineModel,
    manifest_path: Path,
    dataset_root: Path,
    *,
    product_code: str,
    asset_external_id: str,
    split: str = "test",
) -> dict[str, object]:
    """Evaluate a validated manifest split with strict train-to-test SHA-256 leakage guard."""
    metadata = model.metadata()
    if metadata is None:
        raise ValueError("No valid model artifact metadata found")
    raw_train_hashes = metadata.get("training_image_sha256", [])
    train_hashes = (
        {str(h) for h in raw_train_hashes} if isinstance(raw_train_hashes, list) else set()
    )

    with manifest_path.open("r", encoding="utf-8", newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if row.get("split") == split]
    if not rows:
        raise ValueError(f"No rows found for split '{split}' in {manifest_path}")

    labels: list[int] = []
    scores: list[float] = []
    slice_data: dict[str, tuple[list[int], list[float]]] = defaultdict(lambda: ([], []))

    for row in rows:
        sha = row.get("sha256", "")
        if sha and sha in train_hashes:
            raise ValueError(
                f"Train/test split leakage detected for image {row.get('relative_path')}"
            )
        img_path = (dataset_root / row["relative_path"]).resolve()
        result = model.infer(
            img_path, product_code=product_code, asset_external_id=asset_external_id
        )
        if result is None:
            raise ValueError(
                "Model scope does not match requested product_code and asset_external_id"
            )
        label = 1 if row.get("label") == "anomaly" else 0
        labels.append(label)
        scores.append(result.score)
        fmt_key = f"format:{row.get('format', 'unknown')}"
        dim_key = f"resolution:{row.get('width', '?')}x{row.get('height', '?')}"
        slice_data[fmt_key][0].append(label)
        slice_data[fmt_key][1].append(result.score)
        slice_data[dim_key][0].append(label)
        slice_data[dim_key][1].append(result.score)

    raw_threshold = metadata.get("threshold", 0.35)
    threshold = float(raw_threshold) if isinstance(raw_threshold, (float, int)) else 0.35
    report = _compute_classification_metrics(labels, scores, threshold)
    report["split"] = split
    report["model_version"] = str(metadata.get("model_version", "unknown"))
    report["artifact_sha256"] = metadata.get("artifact_sha256")
    report["slices"] = {
        key: _compute_classification_metrics(s_labels, s_scores, threshold)
        for key, (s_labels, s_scores) in sorted(slice_data.items())
    }
    report["interpretation"] = (
        "Held-out research evaluation; not factory performance or automated disposition."
    )
    return report


def benchmark_cpu_inference(
    model: BaselineModel,
    sample_paths: list[Path],
    *,
    product_code: str,
    asset_external_id: str,
    iterations: int = 15,
) -> dict[str, object]:
    """Measure local CPU latency percentiles (ms) and peak Python allocation delta (MB)."""
    if not sample_paths or iterations < 1:
        raise ValueError("Provide at least one image and positive iterations")
    latencies: list[float] = []
    tracemalloc.start()
    try:
        for idx in range(iterations):
            path = sample_paths[idx % len(sample_paths)]
            t0 = time.perf_counter()
            result = model.infer(
                path, product_code=product_code, asset_external_id=asset_external_id
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if result is None:
                raise ValueError("Model incompatible during benchmark")
            latencies.append(elapsed_ms)
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    arr = np.asarray(latencies, dtype=np.float64)
    return {
        "iterations": iterations,
        "p50_ms": round(float(np.percentile(arr, 50)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "p99_ms": round(float(np.percentile(arr, 99)), 3),
        "peak_traced_mb": round(peak_bytes / (1024 * 1024), 4),
    }
