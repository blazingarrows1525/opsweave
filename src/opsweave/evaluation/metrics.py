"""Deterministic ranking, calibration, and confidence-interval evaluation metrics."""

from __future__ import annotations

import math

import numpy as np


def rank_candidates(scores: dict[str, float]) -> list[tuple[str, float]]:
    """Sort candidates descending by score with deterministic ascending service_id tie-break."""
    return sorted(
        scores.items(),
        key=lambda item: (-float(item[1]) if math.isfinite(item[1]) else float("inf"), item[0]),
    )


def ranking_metrics_for_case(
    scores: dict[str, float], ground_truth_service_id: str
) -> dict[str, float]:
    """Compute Hit@1, Hit@3, RR, NDCG@3, NDCG@5, and 1-indexed rank for one incident."""
    ranked = rank_candidates(scores)
    gt_rank: int | None = None
    for idx, (svc_id, _) in enumerate(ranked, start=1):
        if svc_id == ground_truth_service_id:
            gt_rank = idx
            break
    if gt_rank is None:
        return {
            "found": 0.0,
            "rank": float(len(ranked) + 1),
            "acc_at_1": 0.0,
            "acc_at_3": 0.0,
            "mrr": 0.0,
            "ndcg_at_3": 0.0,
            "ndcg_at_5": 0.0,
            "pool_size": float(len(ranked)),
        }
    return {
        "found": 1.0,
        "rank": float(gt_rank),
        "acc_at_1": 1.0 if gt_rank == 1 else 0.0,
        "acc_at_3": 1.0 if gt_rank <= 3 else 0.0,
        "mrr": 1.0 / float(gt_rank),
        "ndcg_at_3": (1.0 / math.log2(gt_rank + 1.0)) if gt_rank <= 3 else 0.0,
        "ndcg_at_5": (1.0 / math.log2(gt_rank + 1.0)) if gt_rank <= 5 else 0.0,
        "pool_size": float(len(ranked)),
    }


def wilson_ci(successes: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Compute Wilson score 95% confidence interval for a binomial proportion."""
    if total <= 0:
        return (0.0, 0.0)
    p_hat = successes / total
    denom = 1.0 + (z * z) / total
    center = (p_hat + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p_hat * (1.0 - p_hat) + (z * z) / (4.0 * total)) / total)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def bootstrap_mean_ci(
    values: list[float],
    *,
    n_resamples: int = 1000,
    seed: int = 42,
) -> tuple[float, float]:
    """Compute non-parametric percentile 95% bootstrap CI for the mean."""
    if not values:
        return (0.0, 0.0)
    arr = np.asarray(values, dtype="float64")
    rng = np.random.default_rng(seed)
    means = np.empty(n_resamples, dtype="float64")
    n = len(arr)
    for i in range(n_resamples):
        sample = arr[rng.integers(0, n, size=n)]
        means[i] = float(np.mean(sample))
    lo, hi = np.percentile(means, [2.5, 97.5])
    return (float(lo), float(hi))


def aggregate_ranking_metrics(
    per_case_rows: list[dict[str, float]],
    *,
    bootstrap_samples: int = 1000,
    seed: int = 42,
) -> dict[str, object]:
    """Aggregate ranking metrics across incidents with honest uncertainty intervals."""
    n = len(per_case_rows)
    if n == 0:
        return {"n_cases": 0}
    hits_1 = sum(int(r["acc_at_1"]) for r in per_case_rows)
    hits_3 = sum(int(r["acc_at_3"]) for r in per_case_rows)
    mrr_vals = [r["mrr"] for r in per_case_rows]
    ndcg3_vals = [r["ndcg_at_3"] for r in per_case_rows]
    ndcg5_vals = [r["ndcg_at_5"] for r in per_case_rows]
    pool_sizes = [r["pool_size"] for r in per_case_rows]
    acc1_ci = wilson_ci(hits_1, n)
    acc3_ci = wilson_ci(hits_3, n)
    mrr_ci = bootstrap_mean_ci(mrr_vals, n_resamples=bootstrap_samples, seed=seed)
    return {
        "n_cases": n,
        "mean_pool_size": round(float(np.mean(pool_sizes)), 2),
        "acc_at_1": round(hits_1 / n, 4),
        "acc_at_1_ci95": [round(acc1_ci[0], 4), round(acc1_ci[1], 4)],
        "acc_at_3": round(hits_3 / n, 4),
        "acc_at_3_ci95": [round(acc3_ci[0], 4), round(acc3_ci[1], 4)],
        "mrr": round(float(np.mean(mrr_vals)), 4),
        "mrr_ci95": [round(mrr_ci[0], 4), round(mrr_ci[1], 4)],
        "ndcg_at_3": round(float(np.mean(ndcg3_vals)), 4),
        "ndcg_at_5": round(float(np.mean(ndcg5_vals)), 4),
        "not_found_cases": sum(1 for r in per_case_rows if r["found"] == 0.0),
    }


def expected_calibration_error(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> float:
    """Compute Expected Calibration Error (ECE) over equal-width probability bins."""
    if len(y_true) == 0:
        return 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = float(len(y_true))
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (probs >= lo) & (probs <= hi if i == n_bins - 1 else probs < hi)
        if np.any(mask):
            acc = float(np.mean(y_true[mask]))
            conf = float(np.mean(probs[mask]))
            ece += (float(np.sum(mask)) / n) * abs(acc - conf)
    return round(ece, 6)
