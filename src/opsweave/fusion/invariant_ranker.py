"""System-invariant relative features and Platt-calibrated LightGBM LambdaRank (M26)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold

from opsweave.common.silence import SILENCE_FEATURE_COLS, add_silence_features
from opsweave.config.settings import EvaluationConfig

RAW_SCALE_COLS: frozenset[str] = frozenset(
    {
        "n_metrics",
        "log_norm_count",
        "log_fault_count",
        "trace_norm_spans",
        "trace_fault_spans",
        "topo_in_degree",
        "topo_out_degree",
    }
)

REL_SIGNAL_SPECS: tuple[tuple[str, str], ...] = (
    ("log_template_jsd", "has_logs"),
    ("log_err_rate_delta", "has_logs"),
    ("log_unseen_template_ratio", "has_logs"),
    ("trace_self_p95_log_ratio", "has_traces"),
    ("trace_self_rz_peak", "has_traces"),
    ("trace_error_rate_delta", "has_traces"),
    ("trace_leaf_error_ratio", "has_traces"),
    ("trace_slowest_span_share", "has_traces"),
)

REL_FEATURE_COLS: tuple[str, ...] = tuple(
    col for base, _ in REL_SIGNAL_SPECS for col in (f"{base}_rel_max", f"{base}_rank_pct")
)


def invariant_feature_names(base_features: list[str]) -> list[str]:
    """Return the 84 system/cadence-invariant feature names (drop 7 raw, add 16 rel + 6 silence)."""
    kept = [c for c in base_features if c not in RAW_SCALE_COLS]
    return sorted({*kept, *REL_FEATURE_COLS, *SILENCE_FEATURE_COLS})


def add_invariant_relative_features(df: pd.DataFrame) -> pd.DataFrame:
    """Populate the 6 M22 silence columns and 16 within-incident log/trace relative columns."""
    out = add_silence_features(df)
    for base, flag in REL_SIGNAL_SPECS:
        rel_col = f"{base}_rel_max"
        pct_col = f"{base}_rank_pct"
        out[rel_col] = 0.0
        out[pct_col] = 0.0
        if base not in out.columns:
            continue
        vals_all = np.nan_to_num(
            out[base].to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0
        )
        flags_all = (
            np.nan_to_num(out[flag].to_numpy(dtype="float64"), nan=0.0)
            if flag in out.columns
            else np.ones(len(out), dtype="float64")
        )
        rel_arr = np.zeros(len(out), dtype="float64")
        pct_arr = np.zeros(len(out), dtype="float64")
        for idx in out.groupby("incident_id", sort=False).indices.values():
            if float(np.max(flags_all[idx])) <= 0.0:
                continue
            vals = vals_all[idx]
            denom = float(np.max(np.abs(vals)))
            if denom > 0.0:
                rel_arr[idx] = np.clip(vals / denom, -1.0, 1.0)
            pct_arr[idx] = (
                pd.Series(vals).rank(pct=True, method="average").to_numpy(dtype="float64")
            )
        out[rel_col] = rel_arr
        out[pct_col] = pct_arr
    return out


def _make_lgbm_ranker(cfg: EvaluationConfig) -> lgb.LGBMRanker:
    return lgb.LGBMRanker(
        objective="lambdarank",
        n_estimators=cfg.supervised_params.lgbm_n_estimators,
        learning_rate=cfg.supervised_params.lgbm_learning_rate,
        num_leaves=cfg.supervised_params.lgbm_num_leaves,
        min_child_samples=cfg.supervised_params.lgbm_min_child_samples,
        random_state=cfg.random_seed,
        n_jobs=1,
        verbose=-1,
    )


def _group_sizes(inc_ids: np.ndarray) -> tuple[np.ndarray, list[int]]:
    order = np.argsort(inc_ids, kind="mergesort")
    sorted_ids = inc_ids[order]
    _, counts = np.unique(sorted_ids, return_counts=True)
    return order, [int(c) for c in counts]


@dataclass
class PlattCalibratedRanker:
    """Group-wise LightGBM LambdaRank calibrated via inner GroupKFold Platt scaling."""

    ranker: Any
    platt: LogisticRegression

    @classmethod
    def fit(
        cls,
        train_df: pd.DataFrame,
        features: list[str],
        cfg: EvaluationConfig,
        *,
        group_col: str = "_group",
        label_col: str = "_label",
    ) -> PlattCalibratedRanker:
        inc_ids = train_df["incident_id"].astype(str).to_numpy()
        x_raw = np.nan_to_num(
            train_df[features].to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0
        )
        y_raw = train_df[label_col].to_numpy(dtype="int64")
        g_raw = train_df[group_col].astype(str).to_numpy()

        # Inner event-grouped OOF margins for leak-free Platt calibration.
        unique_groups = sorted(set(g_raw.tolist()))
        n_splits = min(3, len(unique_groups))
        gkf = GroupKFold(n_splits=n_splits)
        oof_margins = np.zeros(len(train_df), dtype="float64")
        for tr_idx, va_idx in gkf.split(x_raw, y_raw, groups=g_raw):
            ord_tr, gs_tr = _group_sizes(inc_ids[tr_idx])
            tr_sorted = tr_idx[ord_tr]
            inner = _make_lgbm_ranker(cfg)
            inner.fit(x_raw[tr_sorted], y_raw[tr_sorted], group=gs_tr)
            oof_margins[va_idx] = np.asarray(inner.predict(x_raw[va_idx]), dtype="float64")

        platt = LogisticRegression(
            solver="lbfgs", C=1.0, max_iter=500, random_state=cfg.random_seed
        )
        platt.fit(oof_margins.reshape(-1, 1), y_raw)

        ord_all, gs_all = _group_sizes(inc_ids)
        full = _make_lgbm_ranker(cfg)
        full.fit(x_raw[ord_all], y_raw[ord_all], group=gs_all)
        return cls(ranker=full, platt=platt)

    def predict_proba(self, x: np.ndarray) -> np.ndarray:
        x_clean = np.nan_to_num(np.asarray(x, dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0)
        margins = np.asarray(self.ranker.predict(x_clean), dtype="float64")
        return np.asarray(self.platt.predict_proba(margins.reshape(-1, 1)), dtype="float64")[:, 1]
