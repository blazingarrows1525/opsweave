"""Calibrated ensembles & unsupervised modality-gated router (Experiment M5A).

Design rule: all gating weights are computed strictly from the incident's own observed
feature distribution (zero target labels, zero test-domain fitting).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss
from sklearn.model_selection import GroupKFold

from opsweave.config.settings import EvaluationConfig
from opsweave.evaluation.metrics import (
    aggregate_ranking_metrics,
    expected_calibration_error,
    ranking_metrics_for_case,
)
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf
from opsweave.evaluation.splits import assert_no_group_overlap
from opsweave.fusion.multimodal_runner import _feature_groups


def _entropy_concentration(vals: np.ndarray) -> float:
    """Return concentration in [0, 1]: 1 when one entity dominates, 0 when uniform/zero."""
    v = np.clip(np.asarray(vals, dtype="float64"), 0.0, None)
    s = float(v.sum())
    if s <= 1e-12 or len(v) <= 1:
        return 0.0
    p = v / s
    p = p[p > 0.0]
    h = -float(np.sum(p * np.log(p)))
    h_max = float(np.log(len(v)))
    return float(np.clip(1.0 - h / max(h_max, 1e-9), 0.0, 1.0))


def compute_unsupervised_modality_weights(case_df: pd.DataFrame) -> dict[str, float]:
    """Derive non-negative routing weights for (metrics, logs, traces) summing to 1.0.

    Combines modality presence with spatial anomaly concentration (1 - normalised entropy)
    and signal strength so noisy/absent modalities automatically down-weight without labels.
    """
    w_m = 0.0
    if "cusum_max" in case_df.columns and float(case_df["cusum_max"].max()) > 0.0:
        c = case_df["cusum_max"].to_numpy(dtype="float64")
        c_strength = float(np.tanh(float(c.max()) / 12.0))
        w_m = 0.15 + 0.85 * _entropy_concentration(c) * c_strength

    w_l = 0.0
    if "has_logs" in case_df.columns and float(case_df["has_logs"].max()) > 0.0:
        jsd = (
            case_df["log_template_jsd"].to_numpy(dtype="float64")
            if "log_template_jsd" in case_df.columns
            else np.zeros(len(case_df))
        )
        err_d = (
            np.clip(case_df["log_err_rate_delta"].to_numpy(dtype="float64"), 0.0, None)
            if "log_err_rate_delta" in case_df.columns
            else np.zeros(len(case_df))
        )
        l_sig = jsd + 3.0 * err_d
        l_strength = float(np.tanh(float(l_sig.max()) / 0.25))
        w_l = _entropy_concentration(l_sig) * l_strength

    w_t = 0.0
    if "has_traces" in case_df.columns and float(case_df["has_traces"].max()) > 0.0:
        tlr = (
            np.clip(case_df["trace_self_p95_log_ratio"].to_numpy(dtype="float64"), 0.0, None)
            if "trace_self_p95_log_ratio" in case_df.columns
            else np.zeros(len(case_df))
        )
        terr = (
            np.clip(case_df["trace_error_rate_delta"].to_numpy(dtype="float64"), 0.0, None)
            if "trace_error_rate_delta" in case_df.columns
            else np.zeros(len(case_df))
        )
        t_sig = tlr + 4.0 * terr
        t_strength = float(np.tanh(float(t_sig.max()) / 0.6))
        w_t = _entropy_concentration(t_sig) * t_strength

    tot = w_m + w_l + w_t
    if tot <= 1e-9:
        return {"metrics": 1.0, "logs": 0.0, "traces": 0.0}
    return {"metrics": w_m / tot, "logs": w_l / tot, "traces": w_t / tot}


def _score_predictions(
    df: pd.DataFrame,
    scores: np.ndarray,
    *,
    bootstrap_samples: int = 1000,
    seed: int = 42,
) -> dict[str, object]:
    clipped = np.clip(scores, 0.0, 1.0)
    tmp = df[["incident_id", "candidate_service_id", "_label", "_fault"]].copy()
    tmp["_s"] = clipped
    rows: list[dict[str, float]] = []
    by_fault: dict[str, list[dict[str, float]]] = {}
    for _, g in tmp.groupby("incident_id", sort=True):
        pos = g[g["_label"] == 1]
        if pos.empty:
            continue
        gt = str(pos["candidate_service_id"].iloc[0])
        flt = str(pos["_fault"].iloc[0])
        sc_map = {str(s): float(v) for s, v in zip(g["candidate_service_id"], g["_s"], strict=True)}
        r = ranking_metrics_for_case(sc_map, gt)
        rows.append(r)
        by_fault.setdefault(flt, []).append(r)
    agg = aggregate_ranking_metrics(rows, bootstrap_samples=bootstrap_samples, seed=seed)
    y_all = df["_label"].to_numpy(dtype="float64")
    base_rate = float(np.mean(y_all))
    b_const = base_rate * (1.0 - base_rate)
    brier = float(brier_score_loss(y_all, clipped))
    agg["brier_score"] = round(brier, 6)
    agg["brier_skill_vs_const"] = round(1.0 - brier / b_const, 4) if b_const > 0 else 0.0
    agg["ece_10bin"] = expected_calibration_error(y_all, clipped, n_bins=10)
    return {
        "overall": agg,
        "per_fault": {
            f: aggregate_ranking_metrics(fr, bootstrap_samples=bootstrap_samples, seed=seed)
            for f, fr in sorted(by_fault.items())
        },
    }


def _route_scores_per_incident(
    df: pd.DataFrame,
    p_m: np.ndarray,
    p_l: np.ndarray,
    p_t: np.ndarray,
    p_e6: np.ndarray,
    *,
    e6_prior: float = 0.35,
) -> tuple[np.ndarray, dict[str, float]]:
    out = np.zeros(len(df), dtype="float64")
    wm_list: list[float] = []
    wl_list: list[float] = []
    wt_list: list[float] = []
    for _, idx in df.groupby("incident_id", sort=False).groups.items():
        pos = df.index.get_indexer(idx)
        w = compute_unsupervised_modality_weights(df.iloc[pos])
        wm_list.append(w["metrics"])
        wl_list.append(w["logs"])
        wt_list.append(w["traces"])
        expert = w["metrics"] * p_m[pos] + w["logs"] * p_l[pos] + w["traces"] * p_t[pos]
        out[pos] = e6_prior * p_e6[pos] + (1.0 - e6_prior) * expert
    return out, {
        "mean_w_metrics": round(float(np.mean(wm_list)), 4),
        "mean_w_logs": round(float(np.mean(wl_list)), 4),
        "mean_w_traces": round(float(np.mean(wt_list)), 4),
    }


def _fit_and_predict_experts(
    tr_df: pd.DataFrame,
    te_df: pd.DataFrame,
    groups: dict[str, list[str]],
    cfg: EvaluationConfig,
) -> dict[str, np.ndarray]:
    y_tr = tr_df["_label"].to_numpy(dtype="int64")
    g_tr = tr_df["_event_group"].to_numpy()

    def _fit_lgb(cols: list[str]) -> np.ndarray:
        x_tr = tr_df[cols].fillna(0.0).to_numpy(dtype="float64")
        x_te = te_df[cols].fillna(0.0).to_numpy(dtype="float64")
        return np.asarray(_make_lgbm_clf(cfg).fit(x_tr, y_tr).predict_proba(x_te), dtype="float64")[
            :, 1
        ]

    def _fit_platt(cols: list[str]) -> np.ndarray:
        x_tr = tr_df[cols].fillna(0.0).to_numpy(dtype="float64")
        x_te = te_df[cols].fillna(0.0).to_numpy(dtype="float64")
        return np.asarray(
            _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg).predict_proba(x_te), dtype="float64"
        )[:, 1]

    p_m = _fit_lgb(groups["E1_metrics_only"])
    p_l = _fit_lgb(groups["E2_logs_only"])
    p_t = _fit_lgb(groups["E3_traces_only"])
    p_e6_lgb = _fit_lgb(groups["E6_all_plus_topology"])
    p_e6_platt = _fit_platt(groups["E6_all_plus_topology"])
    return {
        "E1_lgbm": p_m,
        "E2_lgbm": p_l,
        "E3_lgbm": p_t,
        "E6_lgbm": p_e6_lgb,
        "E6_platt_lr": p_e6_platt,
    }


def evaluate_m5a_cv(
    df: pd.DataFrame,
    group_col: str,
    cfg: EvaluationConfig,
) -> dict[str, object]:
    """Run leak-free grouped CV comparing E6 base models, soft blend, and modality-gated router."""
    groups = _feature_groups(list(df.columns))
    inc_ids = df["incident_id"].drop_duplicates().sort_values().tolist()
    inc_grp = df[["incident_id", group_col]].drop_duplicates().sort_values("incident_id")[group_col]
    grp_vals = inc_grp.astype(str).tolist()
    n_splits = min(cfg.cv_folds, len(set(grp_vals)))
    gkf = GroupKFold(n_splits=n_splits)
    fold_map: dict[str, int] = {}
    for fi, (_, test_idx) in enumerate(gkf.split(inc_ids, groups=grp_vals)):
        for idx in test_idx:
            fold_map[inc_ids[int(idx)]] = fi
    assert_no_group_overlap(inc_ids, grp_vals, fold_map)

    folds = np.asarray([fold_map[str(i)] for i in df["incident_id"]])
    preds: dict[str, np.ndarray] = {
        k: np.zeros(len(df), dtype="float64")
        for k in (
            "E1_lgbm",
            "E2_lgbm",
            "E3_lgbm",
            "E6_lgbm",
            "E6_platt_lr",
            "M5A_soft_blend_e6",
            "M5A_equal_experts",
            "M5A_modality_gated_e6p35",
            "M5A_modality_gated_pure",
            "M5A_topo_safe_gated",
        )
    }
    mean_ws: list[dict[str, float]] = []
    for fi in range(n_splits):
        tr = folds != fi
        te = folds == fi
        tr_df = df.iloc[tr].reset_index(drop=True)
        te_df = df.iloc[te].reset_index(drop=True)
        ex = _fit_and_predict_experts(tr_df, te_df, groups, cfg)
        for k in ("E1_lgbm", "E2_lgbm", "E3_lgbm", "E6_lgbm", "E6_platt_lr"):
            preds[k][te] = ex[k]
        preds["M5A_soft_blend_e6"][te] = 0.5 * ex["E6_lgbm"] + 0.5 * ex["E6_platt_lr"]
        preds["M5A_equal_experts"][te] = (ex["E1_lgbm"] + ex["E2_lgbm"] + ex["E3_lgbm"]) / 3.0
        r35, w_meta = _route_scores_per_incident(
            te_df, ex["E1_lgbm"], ex["E2_lgbm"], ex["E3_lgbm"], ex["E6_platt_lr"], e6_prior=0.35
        )
        r0, _ = _route_scores_per_incident(
            te_df, ex["E1_lgbm"], ex["E2_lgbm"], ex["E3_lgbm"], ex["E6_platt_lr"], e6_prior=0.0
        )
        # Topo-safe variant: replace raw hub-biased E3 trace expert with topology-normalized E6
        r_safe, _ = _route_scores_per_incident(
            te_df, ex["E1_lgbm"], ex["E2_lgbm"], ex["E6_platt_lr"], ex["E6_lgbm"], e6_prior=0.35
        )
        preds["M5A_modality_gated_e6p35"][te] = r35
        preds["M5A_modality_gated_pure"][te] = r0
        preds["M5A_topo_safe_gated"][te] = r_safe
        mean_ws.append(w_meta)

    avg_w = {
        k: round(float(np.mean([w[k] for w in mean_ws])), 4)
        for k in ("mean_w_metrics", "mean_w_logs", "mean_w_traces")
    }
    return {
        "mean_gate_weights": avg_w,
        "models": {
            m: _score_predictions(
                df, p, bootstrap_samples=cfg.bootstrap_samples, seed=cfg.random_seed
            )
            for m, p in preds.items()
        },
    }


def evaluate_m5a_transfer(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    cfg: EvaluationConfig,
) -> dict[str, object]:
    """Zero-shot transfer from ``train_df`` to ``test_df`` with unsupervised modality gating."""
    g_tr = _feature_groups(list(train_df.columns))
    g_te = _feature_groups(list(test_df.columns))
    shared_groups = {k: sorted(set(g_tr[k]) & set(g_te[k])) for k in g_tr}
    te_reset = test_df.reset_index(drop=True)
    ex = _fit_and_predict_experts(train_df.reset_index(drop=True), te_reset, shared_groups, cfg)
    r35, w_meta = _route_scores_per_incident(
        te_reset, ex["E1_lgbm"], ex["E2_lgbm"], ex["E3_lgbm"], ex["E6_platt_lr"], e6_prior=0.35
    )
    r0, _ = _route_scores_per_incident(
        te_reset, ex["E1_lgbm"], ex["E2_lgbm"], ex["E3_lgbm"], ex["E6_platt_lr"], e6_prior=0.0
    )
    r_safe, _ = _route_scores_per_incident(
        te_reset, ex["E1_lgbm"], ex["E2_lgbm"], ex["E6_platt_lr"], ex["E6_lgbm"], e6_prior=0.35
    )
    preds = {
        **ex,
        "M5A_soft_blend_e6": 0.5 * ex["E6_lgbm"] + 0.5 * ex["E6_platt_lr"],
        "M5A_equal_experts": (ex["E1_lgbm"] + ex["E2_lgbm"] + ex["E3_lgbm"]) / 3.0,
        "M5A_modality_gated_e6p35": r35,
        "M5A_modality_gated_pure": r0,
        "M5A_topo_safe_gated": r_safe,
    }
    return {
        "mean_gate_weights": w_meta,
        "models": {
            m: _score_predictions(
                te_reset, p, bootstrap_samples=cfg.bootstrap_samples, seed=cfg.random_seed
            )
            for m, p in preds.items()
        },
    }
