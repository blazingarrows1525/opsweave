"""Cross-system holdout evaluation (Experiment E10: RE1-OB, RE1-SS, RE1-TT)."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss

from opsweave.common.logging import get_logger
from opsweave.common.security import sha256_file
from opsweave.config.settings import EvaluationConfig
from opsweave.evaluation.metrics import (
    aggregate_ranking_metrics,
    expected_calibration_error,
    ranking_metrics_for_case,
)
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf, _make_lr_pipeline

logger = get_logger(__name__)
_NON_FEATURE_COLS = {"incident_id", "candidate_service_id"}


def _load_system_table(
    system_tag: str,
    processed_dir: Path,
    features_parquet: Path,
) -> tuple[pd.DataFrame, list[str]]:
    incidents = pd.read_parquet(processed_dir / "incidents.parquet")
    feats = pd.read_parquet(features_parquet)
    gt_map = dict(
        zip(
            incidents["incident_id"].astype(str),
            incidents["ground_truth_root_cause_service_id"].astype(str),
            strict=True,
        )
    )
    fault_map = dict(
        zip(
            incidents["incident_id"].astype(str),
            incidents["fault_type"].astype(str),
            strict=True,
        )
    )
    event_map = dict(
        zip(
            incidents["incident_id"].astype(str),
            incidents["split_group_event"].astype(str),
            strict=True,
        )
    )
    feat_cols = [c for c in feats.columns if c not in _NON_FEATURE_COLS]
    df = feats.copy()
    df["_system"] = system_tag
    df["_label"] = [
        1 if str(s) == gt_map[str(i)] else 0
        for i, s in zip(df["incident_id"], df["candidate_service_id"], strict=True)
    ]
    df["_fault"] = [fault_map[str(i)] for i in df["incident_id"]]
    df["_event_group"] = [event_map[str(i)] for i in df["incident_id"]]
    return df, feat_cols


def _score_df(
    test_df: pd.DataFrame,
    scores: np.ndarray,
    *,
    bootstrap_samples: int,
    seed: int,
) -> tuple[dict[str, object], dict[str, object]]:
    scored = test_df[["incident_id", "candidate_service_id", "_label", "_fault"]].copy()
    scored["_score"] = scores
    rows: list[dict[str, float]] = []
    by_fault: dict[str, list[dict[str, float]]] = {}
    for _inc_id, g in scored.groupby("incident_id", sort=True):
        pos = g[g["_label"] == 1]
        if pos.empty:
            continue
        gt = str(pos["candidate_service_id"].iloc[0])
        fault = str(pos["_fault"].iloc[0])
        sc_map = {
            str(s): float(v) for s, v in zip(g["candidate_service_id"], g["_score"], strict=True)
        }
        row = ranking_metrics_for_case(sc_map, gt)
        rows.append(row)
        by_fault.setdefault(fault, []).append(row)

    y_arr = test_df["_label"].to_numpy(dtype="float64")
    base_rate = float(np.mean(y_arr)) if len(y_arr) else 0.0
    brier_const = base_rate * (1.0 - base_rate)
    brier = float(brier_score_loss(y_arr, np.clip(scores, 0.0, 1.0)))
    bss = 1.0 - (brier / brier_const) if brier_const > 0 else 0.0
    summary = aggregate_ranking_metrics(rows, bootstrap_samples=bootstrap_samples, seed=seed)
    summary["brier_score"] = round(brier, 6)
    summary["brier_skill_vs_const"] = round(bss, 4)
    summary["ece_10bin"] = expected_calibration_error(y_arr, np.clip(scores, 0.0, 1.0), n_bins=10)
    fault_summary: dict[str, object] = {
        f: aggregate_ranking_metrics(fr, bootstrap_samples=bootstrap_samples, seed=seed)
        for f, fr in sorted(by_fault.items())
    }
    return summary, fault_summary


def run_cross_system_e10(
    system_specs: dict[str, tuple[Path, Path]],
    cfg: EvaluationConfig,
    out_path: Path,
) -> dict[str, object]:
    """Evaluate leave-one-system-out (LOSO) and pairwise zero-shot transfer across RE1."""
    t0 = time.perf_counter()
    frames: dict[str, pd.DataFrame] = {}
    shared_cols: list[str] | None = None
    feature_hashes: dict[str, str] = {}
    for sys_tag, (proc_dir, feat_path) in sorted(system_specs.items()):
        df, fcols = _load_system_table(sys_tag, proc_dir, feat_path)
        frames[sys_tag] = df
        feature_hashes[sys_tag] = sha256_file(feat_path)
        if shared_cols is None:
            shared_cols = sorted(fcols)
        else:
            shared_cols = sorted(set(shared_cols) & set(fcols))
    assert shared_cols, "No shared feature columns across systems"

    all_sys = sorted(frames.keys())
    unsupervised: dict[str, dict[str, object]] = {}
    for sys_tag in all_sys:
        df = frames[sys_tag]
        unsupervised[sys_tag] = {}
        for col, name in (
            ("robust_z_max", "M1a_robust_zscore_mad"),
            ("ewma_max", "M1b_ewma"),
            ("cusum_max", "M1c_cusum"),
            ("iforest_score", "M1d_isolation_forest"),
        ):
            vals = df[col].to_numpy(dtype="float64")
            denom = float(np.max(np.abs(vals))) or 1.0
            ov, bf = _score_df(
                df,
                vals / denom,
                bootstrap_samples=cfg.bootstrap_samples,
                seed=cfg.random_seed,
            )
            ov.pop("brier_score", None)
            ov.pop("brier_skill_vs_const", None)
            ov.pop("ece_10bin", None)
            unsupervised[sys_tag][name] = {"overall": ov, "per_fault": bf}

    def _fit_and_eval(train_df: pd.DataFrame, test_df: pd.DataFrame) -> dict[str, object]:
        x_tr = train_df[shared_cols].to_numpy(dtype="float64")
        y_tr = train_df["_label"].to_numpy(dtype="int64")
        g_tr = train_df["_event_group"].to_numpy()
        x_te = test_df[shared_cols].to_numpy(dtype="float64")

        models = {
            "M4a_metrics_logreg": _make_lr_pipeline(cfg, class_weight="balanced").fit(x_tr, y_tr),
            "M4b_metrics_lightgbm": _make_lgbm_clf(cfg).fit(x_tr, y_tr),
            "M4c_metrics_logreg_platt": _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg),
        }
        out: dict[str, object] = {}
        for m_name, model in models.items():
            probs = np.asarray(model.predict_proba(x_te), dtype="float64")[:, 1]
            ov, bf = _score_df(
                test_df,
                probs,
                bootstrap_samples=cfg.bootstrap_samples,
                seed=cfg.random_seed,
            )
            out[m_name] = {"overall": ov, "per_fault": bf}
        return out

    loso: dict[str, object] = {}
    for held_out in all_sys:
        train_df = pd.concat([frames[s] for s in all_sys if s != held_out], ignore_index=True)
        test_df = frames[held_out]
        loso[f"holdout_{held_out}"] = _fit_and_eval(train_df, test_df)

    pairwise: dict[str, object] = {}
    for src_sys in all_sys:
        for tgt_sys in all_sys:
            if src_sys == tgt_sys:
                continue
            pairwise[f"{src_sys}_to_{tgt_sys}"] = _fit_and_eval(frames[src_sys], frames[tgt_sys])

    report: dict[str, object] = {
        "experiment_id": "exp_e10_cross_system_re1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "systems": all_sys,
        "shared_feature_count": len(shared_cols),
        "feature_parquet_sha256": feature_hashes,
        "random_seed": cfg.random_seed,
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        "unsupervised_by_system": unsupervised,
        "leave_one_system_out": loso,
        "pairwise_transfer": pairwise,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    logger.info("cross_system_e10_complete", output=str(out_path))
    return report
