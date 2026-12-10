"""Small-data binary evaluation helpers for image anomaly scores."""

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
    predicted = [int(score >= threshold) for score in scores]
    tp = sum(actual == 1 and guess == 1 for actual, guess in zip(labels, predicted, strict=True))
    fp = sum(actual == 0 and guess == 1 for actual, guess in zip(labels, predicted, strict=True))
    tn = sum(actual == 0 and guess == 0 for actual, guess in zip(labels, predicted, strict=True))
    fn = sum(actual == 1 and guess == 0 for actual, guess in zip(labels, predicted, strict=True))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "model_version": str(metadata.get("model_version", "unknown")),
        "sample_count": len(labels),
        "normal_count": len(normal_paths),
        "anomaly_count": len(anomaly_paths),
        "threshold": threshold,
        "true_positive": tp,
        "false_positive": fp,
        "true_negative": tn,
        "false_negative": fn,
        "precision": precision,
        "precision_ci_95": wilson_interval(tp, tp + fp),
        "recall": recall,
        "recall_ci_95": wilson_interval(tp, tp + fn),
        "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
        "false_positive_rate_ci_95": wilson_interval(fp, fp + tn),
        "false_negative_rate": fn / (fn + tp) if fn + tp else 0.0,
        "false_negative_rate_ci_95": wilson_interval(fn, fn + tp),
        "roc_auc": binary_auc(labels, scores),
        "scope": f"product={product_code};asset={asset_external_id}",
        "interpretation": (
            "Research benchmark only; not factory performance or quality disposition."
        ),
    }
