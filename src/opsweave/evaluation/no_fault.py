"""E12-offline: false alarms on real fault-free telemetry (matched placebo trials).

RCAEval records several minutes of healthy telemetry before every injected fault. Each case
therefore yields two trials with identical geometry (adjacent baseline, same test length):

* placebo: baseline = first half of the normal window, test = second half (no fault present)
* fault:   baseline = second half of the normal window, test = same length after injection

Labels are used only to group folds and to score ranking accuracy, never to build a statistic.
This does not replace live OpenTelemetry Demo trials (E12), which stay ``NOT_MEASURED``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

from opsweave.metrics.detectors import _robust_z_scores
from opsweave.verification.verifier import evaluate_evidence_sufficiency

# Declared before measurement. All of them already exist as served per-service features.
CANDIDATE_STATISTICS: tuple[str, ...] = (
    "cusum_max",
    "robust_z_max",
    "robust_z_faulty_mean_max",
    "faulty_tp_rate",
)
_Z_THRESHOLD = 3.5


def cusum_peak(baseline: np.ndarray, test: np.ndarray, *, k: float, eps: float) -> float:
    """Peak two-sided CUSUM over ``test``; vectorised form of ``detectors._cusum_scores``."""
    base = baseline[np.isfinite(baseline)]
    if base.size == 0 or test.size == 0:
        return 0.0
    mean, std = float(np.mean(base)), max(float(np.std(base)), eps)
    full = np.concatenate([baseline, test])
    z = np.clip((full - mean) / std, -50.0, 50.0)
    finite = np.isfinite(z)
    peak = 0.0
    for signed in (z, -z):
        walk = np.cumsum(np.where(finite, signed - k, 0.0))
        stat = walk - np.minimum(np.minimum.accumulate(walk), 0.0)
        peak = max(peak, float(np.max(stat[baseline.size :])))
    return min(peak, 1.0e5)


def service_statistics(
    baseline: pd.DataFrame, test: pd.DataFrame, *, k: float, eps: float
) -> pd.DataFrame:
    """Per-service statistics from wide frames whose columns are (service_id, metric_name)."""
    rows: dict[str, dict[str, float]] = {}
    hits: dict[str, list[int]] = {}
    for col in baseline.columns:
        svc = str(col[0])
        b = baseline[col].to_numpy(dtype="float64")
        t = test[col].to_numpy(dtype="float64")
        z = _robust_z_scores(b, t, eps)
        row = rows.setdefault(svc, dict.fromkeys(CANDIDATE_STATISTICS, 0.0))
        row["cusum_max"] = max(row["cusum_max"], cusum_peak(b, t, k=k, eps=eps))
        row["robust_z_max"] = max(row["robust_z_max"], float(z.max(initial=0.0)))
        row["robust_z_faulty_mean_max"] = max(
            row["robust_z_faulty_mean_max"], float(z.mean()) if z.size else 0.0
        )
        h = hits.setdefault(svc, [0, 0])
        h[0] += int((z > _Z_THRESHOLD).sum())
        h[1] += int(z.size)
    for svc, (n_hit, n_all) in hits.items():
        rows[svc]["faulty_tp_rate"] = n_hit / n_all if n_all else 0.0
    return pd.DataFrame.from_dict(rows, orient="index").sort_index()


def build_matched_trials(
    long_df: pd.DataFrame, *, k: float = 0.5, eps: float = 1.0e-6
) -> dict[str, pd.DataFrame] | None:
    """Return per-service statistics for the placebo and fault trial of one incident."""
    wide = long_df.pivot_table(
        index="original_timestamp_raw",
        columns=["service_id", "metric_name"],
        values="value",
        aggfunc="first",
        dropna=False,
    ).sort_index()
    phase = long_df.groupby("original_timestamp_raw")["window_phase"].first()
    normal = wide[phase.reindex(wide.index) == "normal"]
    faulty = wide[phase.reindex(wide.index) == "faulty"]
    half = min(len(normal) // 2, len(faulty))
    if half < 30:
        return None
    first, second = normal.iloc[-2 * half : -half], normal.iloc[-half:]
    return {
        "placebo": service_statistics(first, second, k=k, eps=eps),
        "fault": service_statistics(second, faulty.iloc[:half], k=k, eps=eps),
    }


def served_gate_answers(stats: pd.DataFrame) -> bool:
    """Replay the served metric-only path: max-normalised CUSUM through the default gate."""
    peak = max(float(stats["cusum_max"].max()), 1e-6)
    ranked = sorted(
        ((str(s), float(v) / peak) for s, v in stats["cusum_max"].items()),
        key=lambda x: (-x[1], x[0]),
    )
    decision = evaluate_evidence_sufficiency(
        ranked_candidates=ranked,
        modalities_present=["metrics"],
        supporting_signal_count=1,
        contradiction_count=0,
    )
    return decision.status == "SUPPORTED_HYPOTHESIS"


def placebo_threshold(placebo_values: np.ndarray, alpha: float) -> float:
    """Finite-sample conformal threshold: a new healthy window exceeds it w.p. <= alpha."""
    n = len(placebo_values)
    rank = int(np.ceil((n + 1) * (1.0 - alpha)))
    return float("inf") if rank > n else float(np.sort(placebo_values)[rank - 1])


def wilson_interval(successes: int, n: int, z: float = 1.959964) -> list[float]:
    if n == 0:
        return [0.0, 1.0]
    p = successes / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    half = z * float(np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2))) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _rate(flags: Sequence[bool] | np.ndarray) -> dict[str, Any]:
    n, s = len(flags), int(np.sum(flags))
    return {
        "count": s,
        "n": n,
        "rate": round(s / n, 4) if n else None,
        "ci95": wilson_interval(s, n),
    }


def summarise_gate(
    df: pd.DataFrame, placebo_alarm: np.ndarray, fault_alarm: np.ndarray
) -> dict[str, Any]:
    """False-alarm rate on healthy windows, detection on faults, accuracy when answering."""
    correct = df["fault_top1_correct"].to_numpy(dtype=bool)
    return {
        "false_alarm_rate_no_fault": _rate(placebo_alarm),
        "fault_detection_rate": _rate(fault_alarm),
        "top1_accuracy_when_answering": _rate(correct[fault_alarm]),
    }


def evaluate_calibrated_gate(
    df: pd.DataFrame,
    statistic: str,
    *,
    alpha: float,
    splits: list[tuple[np.ndarray, np.ndarray]],
    with_margin_rule: bool = False,
) -> dict[str, Any]:
    """Fit the threshold on calibration placebos only; score held-out placebo and fault trials.

    ``with_margin_rule`` also requires the score and margin checks, as the served policy does.
    """
    placebo = df[f"placebo_{statistic}"].to_numpy(dtype="float64")
    fault = df[f"fault_{statistic}"].to_numpy(dtype="float64")
    p_alarm, f_alarm = np.zeros(len(df), dtype=bool), np.zeros(len(df), dtype=bool)
    thresholds: list[float] = []
    for cal, test in splits:
        thr = placebo_threshold(placebo[cal], alpha)
        thresholds.append(thr)
        p_alarm[test] = placebo[test] > thr
        f_alarm[test] = fault[test] > thr
    if with_margin_rule:
        p_alarm &= df["placebo_served_answers"].to_numpy(dtype=bool)
        f_alarm &= df["fault_served_answers"].to_numpy(dtype=bool)
    out = summarise_gate(df, p_alarm, f_alarm)
    out["fold_thresholds"] = [round(t, 6) for t in thresholds]
    out["by_system"] = {
        s: summarise_gate(df[m], p_alarm[m], f_alarm[m])
        for s in sorted(df["system"].unique())
        for m in [(df["system"] == s).to_numpy()]
    }
    return out


def grouped_splits(df: pd.DataFrame, n_splits: int = 5) -> list[tuple[np.ndarray, np.ndarray]]:
    return list(GroupKFold(n_splits=n_splits).split(df, groups=df["event_group"]))


def leave_one_system_out_splits(df: pd.DataFrame) -> list[tuple[np.ndarray, np.ndarray]]:
    system = df["system"].to_numpy()
    return [(np.where(system != s)[0], np.where(system == s)[0]) for s in sorted(set(system))]
