"""Leakage-free M0/M1 metric anomaly detectors and candidate feature extraction.

All unsupervised baseline statistics are fitted strictly on ``window_phase == "normal"``
(timestamps before fault injection). No label fields are accepted by any detector.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from opsweave.config.settings import DetectorParams

_MAD_SCALE = 1.4826
FEATURE_SET_VERSION = "metrics_v1.1.0"


@dataclass(frozen=True)
class MetricDetectionStats:
    """Per-metric anomaly diagnostics comparing normal vs faulty windows."""

    service_id: str
    metric_name: str
    source_ref: str
    robust_z_peak: float
    robust_z_mean_faulty: float
    ewma_peak: float
    cusum_peak: float
    raw_abs_max: float
    normal_fp_rate: float
    faulty_tp_rate: float
    detection_delay_s: float | None
    missing_ratio: float


@dataclass(frozen=True)
class CaseDetectorResult:
    """All unsupervised detector scores, candidate features, and delay stats for one case."""

    incident_id: str
    candidate_ids: list[str]
    scores_by_detector: dict[str, dict[str, float]]
    evidence_refs_by_service: dict[str, list[str]]
    candidate_features: pd.DataFrame
    rc_detection_delay_s: dict[str, float | None]
    point_metrics_by_service: dict[str, dict[str, float]]


def _safe_normal_series(values: np.ndarray) -> np.ndarray:
    finite = values[np.isfinite(values)]
    return finite


def _robust_z_scores(
    normal_vals: np.ndarray,
    full_vals: np.ndarray,
    mad_epsilon: float,
) -> np.ndarray:
    """Compute |x - median_normal| / max(1.4826 * MAD_normal, eps) safely."""
    norm_finite = _safe_normal_series(normal_vals)
    if norm_finite.size == 0:
        return np.zeros(len(full_vals), dtype="float64")
    med = float(np.median(norm_finite))
    mad = float(np.median(np.abs(norm_finite - med)))
    scale = max(_MAD_SCALE * mad, mad_epsilon)
    if mad == 0.0:
        # Constant baseline: fallback to non-zero std if available, else penalise any shift gently
        std = float(np.std(norm_finite))
        scale = max(std, mad_epsilon)
    out = np.zeros(len(full_vals), dtype="float64")
    finite_mask = np.isfinite(full_vals)
    out[finite_mask] = np.abs(full_vals[finite_mask] - med) / scale
    # Cap extreme divisions on strictly constant baselines to avoid single-float inf dominance
    return np.clip(out, 0.0, 1.0e4)


def exceedance_counts(
    baseline: np.ndarray, test: np.ndarray, *, z_threshold: float = 3.5, mad_epsilon: float = 1.0e-6
) -> tuple[int, int]:
    """Return (samples with robust |z| above threshold, samples) for the post-alert window."""
    z = _robust_z_scores(baseline, test, mad_epsilon)
    return int((z > z_threshold).sum()), int(z.size)


def _ewma_scores(
    normal_vals: np.ndarray,
    full_vals: np.ndarray,
    alpha: float,
    mad_epsilon: float,
) -> np.ndarray:
    """Standardised EWMA absolute deviation relative to normal-window mean and std."""
    norm_finite = _safe_normal_series(normal_vals)
    if norm_finite.size == 0:
        return np.zeros(len(full_vals), dtype="float64")
    mean = float(np.mean(norm_finite))
    std = max(float(np.std(norm_finite)), mad_epsilon)
    asym_std = std * float(np.sqrt(alpha / (2.0 - alpha)))
    denom = max(asym_std, mad_epsilon)
    if np.all(np.isfinite(full_vals)):
        padded = np.empty(len(full_vals) + 1, dtype="float64")
        padded[0] = mean
        padded[1:] = full_vals
        ema = pd.Series(padded).ewm(alpha=alpha, adjust=False).mean().to_numpy(dtype="float64")[1:]
        return np.asarray(np.clip(np.abs(ema - mean) / denom, 0.0, 1.0e4), dtype="float64")
    z = mean
    scores = np.zeros(len(full_vals), dtype="float64")
    for idx, val in enumerate(full_vals):
        if np.isfinite(val):
            z = alpha * float(val) + (1.0 - alpha) * z
        scores[idx] = abs(z - mean) / denom
    return np.clip(scores, 0.0, 1.0e4)


def _cusum_scores(
    normal_vals: np.ndarray,
    full_vals: np.ndarray,
    k: float,
    mad_epsilon: float,
) -> np.ndarray:
    """Two-sided tabular CUSUM statistic normalised by normal-window mean and std."""
    norm_finite = _safe_normal_series(normal_vals)
    if norm_finite.size == 0:
        return np.zeros(len(full_vals), dtype="float64")
    mean = float(np.mean(norm_finite))
    std = max(float(np.std(norm_finite)), mad_epsilon)
    s_pos = 0.0
    s_neg = 0.0
    scores = np.zeros(len(full_vals), dtype="float64")
    for idx, val in enumerate(full_vals):
        if np.isfinite(val):
            z = float(np.clip((float(val) - mean) / std, -50.0, 50.0))
            s_pos = max(0.0, s_pos + z - k)
            s_neg = max(0.0, s_neg - z - k)
        scores[idx] = max(s_pos, s_neg)
    return np.clip(scores, 0.0, 1.0e5)


def _deterministic_random_score(incident_id: str, service_id: str, seed: int) -> float:
    """Cross-run deterministic uniform [0, 1) score for M0a random baseline."""
    digest = hashlib.sha256(f"{seed}|{incident_id}|{service_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)


def _isolation_forest_service_score(
    normal_mat: np.ndarray,
    faulty_mat: np.ndarray,
    params: DetectorParams,
    seed: int,
) -> float:
    """Fit IsolationForest strictly on normal-window matrix and score faulty window."""
    if normal_mat.shape[0] < params.min_normal_points or normal_mat.shape[1] == 0:
        return 0.0
    if faulty_mat.shape[0] == 0:
        return 0.0
    has_finite = np.any(np.isfinite(normal_mat), axis=0)
    medians = np.zeros(normal_mat.shape[1], dtype="float64")
    if np.any(has_finite):
        medians[has_finite] = np.nanmedian(normal_mat[:, has_finite], axis=0)
    norm_clean = np.where(np.isfinite(normal_mat), normal_mat, medians)
    fault_clean = np.where(np.isfinite(faulty_mat), faulty_mat, medians)
    if np.all(np.std(norm_clean, axis=0) == 0.0):
        # Constant baseline across all metrics of the service: any shift is anomalous
        return float(np.mean(np.any(fault_clean != medians, axis=1)))
    clf = IsolationForest(
        n_estimators=params.iforest_estimators,
        contamination=params.iforest_contamination,
        random_state=seed,
        n_jobs=1,
    )
    clf.fit(norm_clean)
    # decision_function < 0 => anomalous; negate so higher score means more anomalous
    norm_scores = -clf.decision_function(norm_clean)
    fault_scores = -clf.decision_function(fault_clean)
    return float(max(0.0, float(np.quantile(fault_scores, 0.90)) - float(np.median(norm_scores))))


def analyze_case_metrics(
    long_df: pd.DataFrame,
    incident_id: str,
    params: DetectorParams,
    *,
    seed: int = 42,
) -> CaseDetectorResult:
    """Run all M0/M1 unsupervised metric detectors and extract candidate features.

    Strictly forbids label columns; fits baseline statistics only on ``window_phase == "normal"``.
    """
    required_cols = {
        "service_id",
        "metric_name",
        "original_timestamp_raw",
        "value",
        "window_phase",
        "source_ref",
    }
    missing = required_cols - set(long_df.columns)
    if missing:
        msg = f"Missing required canonical columns for detection: {sorted(missing)}"
        raise ValueError(msg)

    candidate_ids = sorted(long_df["service_id"].astype(str).unique().tolist())
    per_metric_stats: list[MetricDetectionStats] = []
    evidence_refs: dict[str, list[str]] = {svc: [] for svc in candidate_ids}
    point_metrics: dict[str, dict[str, float]] = {}

    service_frames: dict[str, dict[str, pd.DataFrame]] = {svc: {} for svc in candidate_ids}
    for (svc_id, metric_name), grp in long_df.groupby(["service_id", "metric_name"], sort=True):
        svc_key = str(svc_id)
        m_key = str(metric_name)
        g_sorted = grp.sort_values("original_timestamp_raw")
        service_frames[svc_key][m_key] = g_sorted

    scores_rand: dict[str, float] = {}
    scores_raw: dict[str, float] = {}
    scores_rz: dict[str, float] = {}
    scores_ewma: dict[str, float] = {}
    scores_cusum: dict[str, float] = {}
    scores_iforest: dict[str, float] = {}
    rc_delays: dict[str, float | None] = {}
    feature_rows: list[dict[str, float | str]] = []

    for svc_id in candidate_ids:
        scores_rand[svc_id] = _deterministic_random_score(incident_id, svc_id, seed)
        metrics_map = service_frames[svc_id]
        svc_stats: list[MetricDetectionStats] = []

        # Collect matrices aligned on raw timestamp for IsolationForest
        normal_cols: list[pd.Series] = []
        faulty_cols: list[pd.Series] = []
        svc_norm_fp_hits = 0
        svc_norm_total = 0
        svc_fault_tp_hits = 0
        svc_fault_total = 0

        for m_name, grp in metrics_map.items():
            raw_vals = grp["value"].to_numpy(dtype="float64", na_value=np.nan)
            raw_ts = grp["original_timestamp_raw"].to_numpy(dtype="int64")
            is_norm = grp["window_phase"].to_numpy() == "normal"
            is_fault = ~is_norm
            sref = str(grp["source_ref"].iloc[0])

            norm_vals = raw_vals[is_norm]
            fault_vals = raw_vals[is_fault]
            fault_ts = raw_ts[is_fault]

            rz_all = _robust_z_scores(norm_vals, raw_vals, params.mad_epsilon)
            ew_all = _ewma_scores(norm_vals, raw_vals, params.ewma_alpha, params.mad_epsilon)
            cu_all = _cusum_scores(norm_vals, raw_vals, params.cusum_k, params.mad_epsilon)

            rz_norm = rz_all[is_norm]
            rz_fault = rz_all[is_fault]
            ew_fault = ew_all[is_fault]
            cu_fault = cu_all[is_fault]

            finite_fault = fault_vals[np.isfinite(fault_vals)]
            raw_abs_max = float(np.max(np.abs(finite_fault))) if finite_fault.size else 0.0
            rz_peak = float(np.max(rz_fault)) if rz_fault.size else 0.0
            rz_mean = float(np.mean(rz_fault)) if rz_fault.size else 0.0
            ew_peak = float(np.max(ew_fault)) if ew_fault.size else 0.0
            cu_peak = float(np.max(cu_fault)) if cu_fault.size else 0.0
            missing_ratio = float(np.isnan(raw_vals).mean()) if raw_vals.size else 1.0

            n_fp = int((rz_norm > params.zscore_threshold).sum()) if rz_norm.size else 0
            n_tp = int((rz_fault > params.zscore_threshold).sum()) if rz_fault.size else 0
            svc_norm_fp_hits += n_fp
            svc_norm_total += int(rz_norm.size)
            svc_fault_tp_hits += n_tp
            svc_fault_total += int(rz_fault.size)

            delay_s: float | None = None
            if fault_ts.size > 0 and n_tp > 0:
                first_idx = int(np.argmax(rz_fault > params.zscore_threshold))
                delay_s = float(fault_ts[first_idx] - fault_ts[0])

            st = MetricDetectionStats(
                service_id=svc_id,
                metric_name=m_name,
                source_ref=sref,
                robust_z_peak=rz_peak,
                robust_z_mean_faulty=rz_mean,
                ewma_peak=ew_peak,
                cusum_peak=cu_peak,
                raw_abs_max=raw_abs_max,
                normal_fp_rate=float(n_fp / rz_norm.size) if rz_norm.size else 0.0,
                faulty_tp_rate=float(n_tp / rz_fault.size) if rz_fault.size else 0.0,
                detection_delay_s=delay_s,
                missing_ratio=missing_ratio,
            )
            svc_stats.append(st)
            per_metric_stats.append(st)

            idx_series = pd.Series(raw_vals, index=raw_ts, name=m_name)
            idx_series = idx_series[~idx_series.index.duplicated(keep="first")]
            normal_cols.append(idx_series.loc[idx_series.index.isin(raw_ts[is_norm])])
            faulty_cols.append(idx_series.loc[idx_series.index.isin(fault_ts)])

        norm_mat = (
            pd.concat(normal_cols, axis=1).to_numpy(dtype="float64", na_value=np.nan)
            if normal_cols
            else np.empty((0, 0))
        )
        fault_mat = (
            pd.concat(faulty_cols, axis=1).to_numpy(dtype="float64", na_value=np.nan)
            if faulty_cols
            else np.empty((0, 0))
        )
        if_score = _isolation_forest_service_score(norm_mat, fault_mat, params, seed=seed)

        svc_stats_sorted = sorted(svc_stats, key=lambda s: s.robust_z_peak, reverse=True)
        evidence_refs[svc_id] = [s.source_ref for s in svc_stats_sorted[:3]]

        rz_vals = [s.robust_z_peak for s in svc_stats]
        rz_means = [s.robust_z_mean_faulty for s in svc_stats]
        ew_vals = [s.ewma_peak for s in svc_stats]
        cu_vals = [s.cusum_peak for s in svc_stats]
        raw_vals_list = [s.raw_abs_max for s in svc_stats]
        delays = [s.detection_delay_s for s in svc_stats if s.detection_delay_s is not None]

        scores_raw[svc_id] = max(raw_vals_list, default=0.0)
        scores_rz[svc_id] = max(rz_vals, default=0.0)
        scores_ewma[svc_id] = max(ew_vals, default=0.0)
        scores_cusum[svc_id] = max(cu_vals, default=0.0)
        scores_iforest[svc_id] = if_score
        rc_delays[svc_id] = min(delays) if delays else None

        norm_fp_rate = float(svc_norm_fp_hits / svc_norm_total) if svc_norm_total else 0.0
        fault_tp_rate = float(svc_fault_tp_hits / svc_fault_total) if svc_fault_total else 0.0
        point_metrics[svc_id] = {
            "normal_fp_rate": norm_fp_rate,
            "faulty_tp_rate": fault_tp_rate,
            "normal_points": float(svc_norm_total),
            "faulty_points": float(svc_fault_total),
            "normal_fp_hits": float(svc_norm_fp_hits),
            "faulty_tp_hits": float(svc_fault_tp_hits),
        }

        feature_rows.append(
            {
                "incident_id": incident_id,
                "candidate_service_id": svc_id,
                "n_metrics": float(len(svc_stats)),
                "robust_z_max": max(rz_vals, default=0.0),
                "robust_z_mean": float(np.mean(rz_vals)) if rz_vals else 0.0,
                "robust_z_faulty_mean_max": max(rz_means, default=0.0),
                "ewma_max": max(ew_vals, default=0.0),
                "ewma_mean": float(np.mean(ew_vals)) if ew_vals else 0.0,
                "cusum_max": max(cu_vals, default=0.0),
                "cusum_mean": float(np.mean(cu_vals)) if cu_vals else 0.0,
                "iforest_score": if_score,
                "normal_fp_rate": norm_fp_rate,
                "faulty_tp_rate": fault_tp_rate,
                "min_detection_delay_s": min(delays) if delays else -1.0,
                "has_detection": 1.0 if delays else 0.0,
                "missing_ratio_mean": float(np.mean([s.missing_ratio for s in svc_stats]))
                if svc_stats
                else 1.0,
                # Per-metric-family peak robust z (missing families default to 0.0 + flag)
                "rz_cpu": max(
                    (s.robust_z_peak for s in svc_stats if s.metric_name == "cpu"), default=0.0
                ),
                "rz_mem": max(
                    (s.robust_z_peak for s in svc_stats if s.metric_name == "mem"), default=0.0
                ),
                "rz_load": max(
                    (s.robust_z_peak for s in svc_stats if s.metric_name == "load"), default=0.0
                ),
                "rz_latency": max(
                    (s.robust_z_peak for s in svc_stats if s.metric_name == "latency"), default=0.0
                ),
                "rz_error": max(
                    (s.robust_z_peak for s in svc_stats if s.metric_name == "error"), default=0.0
                ),
                "rz_latency_50": max(
                    (s.robust_z_peak for s in svc_stats if s.metric_name == "latency-50"),
                    default=0.0,
                ),
                "rz_latency_90": max(
                    (s.robust_z_peak for s in svc_stats if s.metric_name == "latency-90"),
                    default=0.0,
                ),
                "rz_workload": max(
                    (s.robust_z_peak for s in svc_stats if s.metric_name == "workload"), default=0.0
                ),
            }
        )

    feat_df = pd.DataFrame(feature_rows)
    # Within-incident relative features (zero cross-incident leakage, zero label use)
    for col in ("robust_z_max", "ewma_max", "cusum_max", "iforest_score"):
        c_max = float(feat_df[col].max()) if not feat_df.empty else 0.0
        c_std = float(feat_df[col].std(ddof=0)) if len(feat_df) > 1 else 0.0
        c_mean = float(feat_df[col].mean()) if not feat_df.empty else 0.0
        feat_df[f"{col}_rel_max"] = feat_df[col] / c_max if c_max > 0 else 0.0
        feat_df[f"{col}_rel_z"] = (feat_df[col] - c_mean) / c_std if c_std > 0 else 0.0
        feat_df[f"{col}_rank_pct"] = feat_df[col].rank(pct=True, ascending=True)

    return CaseDetectorResult(
        incident_id=incident_id,
        candidate_ids=candidate_ids,
        scores_by_detector={
            "M0a_random_uniform": scores_rand,
            "M0b_max_abs_raw_value": scores_raw,
            "M1a_robust_zscore_mad": scores_rz,
            "M1b_ewma": scores_ewma,
            "M1c_cusum": scores_cusum,
            "M1d_isolation_forest": scores_iforest,
        },
        evidence_refs_by_service=evidence_refs,
        candidate_features=feat_df,
        rc_detection_delay_s=rc_delays,
        point_metrics_by_service=point_metrics,
    )
