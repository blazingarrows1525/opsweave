"""Baseline-relative, duration-invariant silence features for dead-service visibility.

Computes per-service volume-drop features normalized against the incident's own peer median
survival ratio so both unequal pre/post window lengths and cluster-wide traffic collapses
cancel out algebraically (Milestone 22).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MIN_SILENCE_NORM_COUNT = 10

LOG_SILENCE_COLS: tuple[str, ...] = (
    "log_peer_drop_frac",
    "log_excess_drop_log",
    "log_drop_z",
)
TRACE_SILENCE_COLS: tuple[str, ...] = (
    "trace_peer_drop_frac",
    "trace_excess_drop_log",
    "trace_drop_z",
)
SILENCE_FEATURE_COLS: tuple[str, ...] = (*LOG_SILENCE_COLS, *TRACE_SILENCE_COLS)


def compute_silence_arrays(
    norm_counts: np.ndarray,
    fault_counts: np.ndarray,
    *,
    min_norm_count: int = MIN_SILENCE_NORM_COUNT,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return ``(peer_drop_frac, excess_drop_log, drop_z)`` for one incident's services."""
    n = np.maximum(0.0, np.nan_to_num(np.asarray(norm_counts, dtype="float64"), nan=0.0))
    f = np.maximum(0.0, np.nan_to_num(np.asarray(fault_counts, dtype="float64"), nan=0.0))
    size = len(n)
    zeros = np.zeros(size, dtype="float64")
    active = n >= float(min_norm_count)
    if int(active.sum()) < 2:
        return zeros.copy(), zeros.copy(), zeros.copy()

    surv = f[active] / n[active]
    r_med = float(np.median(surv))
    if r_med <= 0.0:
        return zeros.copy(), zeros.copy(), zeros.copy()

    log_drops_active = np.log((n[active] + 1.0) / (f[active] + 1.0))
    med_log_drop = float(np.median(log_drops_active))

    peer_drop_frac = zeros.copy()
    excess_drop_log = zeros.copy()
    drop_z = zeros.copy()

    n_a = n[active]
    f_a = f[active]
    peer_drop_frac[active] = np.clip(1.0 - (f_a / n_a) / r_med, 0.0, 1.0)
    excess_drop_log[active] = np.clip(np.log((n_a + 1.0) / (f_a + 1.0)) - med_log_drop, 0.0, 10.0)
    expected = n_a * r_med
    drop_z[active] = np.clip((expected - f_a) / np.sqrt(np.maximum(expected, 1.0)), 0.0, 100.0)
    return peer_drop_frac, excess_drop_log, drop_z


def add_silence_features(
    df: pd.DataFrame,
    *,
    min_norm_count: int = MIN_SILENCE_NORM_COUNT,
) -> pd.DataFrame:
    """Return a copy of ``df`` with all six peer-relative silence columns populated."""
    out = df.copy()
    specs = (
        ("log_norm_count", "log_fault_count", LOG_SILENCE_COLS),
        ("trace_norm_spans", "trace_fault_spans", TRACE_SILENCE_COLS),
    )
    for norm_col, fault_col, cols in specs:
        for col in cols:
            out[col] = 0.0
        if norm_col not in out.columns or fault_col not in out.columns:
            continue
        p_arr = np.zeros(len(out), dtype="float64")
        e_arr = np.zeros(len(out), dtype="float64")
        z_arr = np.zeros(len(out), dtype="float64")
        for idx in out.groupby("incident_id", sort=False).indices.values():
            p_i, e_i, z_i = compute_silence_arrays(
                out[norm_col].to_numpy(dtype="float64")[idx],
                out[fault_col].to_numpy(dtype="float64")[idx],
                min_norm_count=min_norm_count,
            )
            p_arr[idx] = p_i
            e_arr[idx] = e_i
            z_arr[idx] = z_i
        out[cols[0]] = p_arr
        out[cols[1]] = e_arr
        out[cols[2]] = z_arr
    return out


MIN_DEAD_NORM_SPANS = 50.0
MIN_DEAD_PEER_SURVIVAL = 0.25
MIN_DEAD_EXPECTED_SPANS = 20.0
MAX_DEAD_ALIVE_RATIO = 0.02


def detect_hard_silent_service(
    service_ids: list[str],
    norm_spans: np.ndarray,
    fault_spans: np.ndarray,
    *,
    min_norm_spans: float = MIN_DEAD_NORM_SPANS,
    min_peer_survival: float = MIN_DEAD_PEER_SURVIVAL,
    min_expected_spans: float = MIN_DEAD_EXPECTED_SPANS,
    max_alive_ratio: float = MAX_DEAD_ALIVE_RATIO,
    min_active_norm: float = float(MIN_SILENCE_NORM_COUNT),
) -> str | None:
    """Return the unique service that suffered a >=98% span disappearance while peers stayed alive.

    Returns ``None`` if peers collapsed (``r_med < min_peer_survival``), fewer than 2 active
    services exist, or 0 / >=2 services match (Milestone 25).
    """
    n = np.maximum(0.0, np.nan_to_num(np.asarray(norm_spans, dtype="float64"), nan=0.0))
    f = np.maximum(0.0, np.nan_to_num(np.asarray(fault_spans, dtype="float64"), nan=0.0))
    active = n >= min_active_norm
    if int(active.sum()) < 2:
        return None
    r_med = float(np.median(f[active] / n[active]))
    if r_med < min_peer_survival:
        return None
    expected = n * r_med
    silent = (
        (n >= min_norm_spans) & (expected >= min_expected_spans) & (f <= max_alive_ratio * expected)
    )
    hits = np.flatnonzero(silent)
    if len(hits) != 1:
        return None
    return str(service_ids[int(hits[0])])
