"""Train leak-free production M5C_tri_blend ranker bundle for live FastAPI serving.

Produces:
- Gitignored model bundle under ``artifacts/m5_prod_v1/``:
  - ``oof_predictions.parquet``: strictly leak-free predictions for all 360 multimodal cases
    (5-fold event-grouped OOF for RE2-OB/SS/TT; zero-shot RE2->RE3 transfer for RE3-OB/SS/TT).
  - ``pooled_re2_lgbm.joblib`` & ``pooled_re2_platt_lr.joblib``: fitted on pooled RE2 (270 cases)
    for scoring future unseen incidents.
  - ``manifest.json``: SHA-256 digests, feature columns, and exact leak-free validation metrics.
- Tracked summary JSON (zero weights/data) under ``experiments/fusion/m5_prod_oof_v1/results.json``.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss
from sklearn.model_selection import GroupKFold

from opsweave.common.security import sha256_file
from opsweave.config.settings import EvaluationConfig
from opsweave.evaluation.metrics import (
    aggregate_ranking_metrics,
    expected_calibration_error,
    ranking_metrics_for_case,
)
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf
from opsweave.evaluation.splits import assert_no_group_overlap
from opsweave.fusion.m5c_hybrid import _train_predict_listwise_fold
from opsweave.fusion.multimodal_runner import _feature_groups
from opsweave.fusion.neural_ranker import _modality_split_cols


def _score_subset(df: pd.DataFrame, col: str, seed: int = 42) -> dict[str, Any]:
    rows: list[dict[str, float]] = []
    for _, g in df.groupby("incident_id", sort=True):
        pos = g[g["_label"] == 1]
        if pos.empty:
            continue
        gt = str(pos["candidate_service_id"].iloc[0])
        sc_map = {str(s): float(v) for s, v in zip(g["candidate_service_id"], g[col], strict=True)}
        rows.append(ranking_metrics_for_case(sc_map, gt))
    agg: dict[str, Any] = dict(aggregate_ranking_metrics(rows, bootstrap_samples=1000, seed=seed))
    y_all = df["_label"].to_numpy(dtype="float64")
    p_all = np.clip(df[col].to_numpy(dtype="float64"), 0.0, 1.0)
    base_rate = float(np.mean(y_all))
    b_const = base_rate * (1.0 - base_rate)
    brier = float(brier_score_loss(y_all, p_all))
    agg["brier_score"] = round(brier, 6)
    agg["brier_skill_vs_const"] = round(1.0 - brier / b_const, 4) if b_const > 0 else 0.0
    agg["ece_10bin"] = expected_calibration_error(y_all, p_all, n_bins=10)
    return agg


def main() -> None:
    t0 = time.perf_counter()
    cfg = EvaluationConfig(
        experiment_id="exp_m5_prod_oof_serving_bundle_v1",
        data_config=Path("configs/data/rcaeval_re2ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob"),
        output_dir=Path("experiments/fusion/m5_prod_oof_v1"),
        artifacts_dir=Path("artifacts/m5_prod_v1"),
        cv_folds=5,
        random_seed=42,
    )

    re2_paths = (
        ("RE2-OB", Path("experiments/fusion/re2ob_full_v1/multimodal_features.parquet")),
        ("RE2-SS", Path("experiments/fusion/re2ss_full_v1/multimodal_features.parquet")),
        ("RE2-TT", Path("experiments/fusion/re2tt_full_v1/multimodal_features.parquet")),
    )
    re3_paths = (
        ("RE3-OB", Path("experiments/fusion/re3ob_v1/multimodal_features.parquet")),
        ("RE3-SS", Path("experiments/fusion/re3ss_v1/multimodal_features.parquet")),
        ("RE3-TT", Path("experiments/fusion/re3tt_v1/multimodal_features.parquet")),
    )
    re2_dfs = []
    for ds_name, p in re2_paths:
        f = pd.read_parquet(p)
        f["_suite"] = ds_name
        re2_dfs.append(f)
    re3_dfs = []
    for ds_name, p in re3_paths:
        f = pd.read_parquet(p)
        f["_suite"] = ds_name
        re3_dfs.append(f)

    re2_all = pd.concat(re2_dfs, ignore_index=True)
    re3_all = pd.concat(re3_dfs, ignore_index=True)

    # Intersect strictly shared E6 & modality columns across all 6 multimodal suites
    common_cols = (set(re2_all.columns) & set(re3_all.columns)) - {"_suite", "_oof_group"}
    for f in [*re2_dfs, *re3_dfs]:
        common_cols &= set(f.columns)
    shared_e6 = sorted(_feature_groups(sorted(common_cols))["E6_all_plus_topology"])
    shared_m = _modality_split_cols(sorted(common_cols))
    mod_counts = {k: len(v) for k, v in shared_m.items()}
    print(f"Shared E6 features: {len(shared_e6)}; modality splits: {mod_counts}")

    # 1. Strictly leak-free 5-fold event-grouped OOF over pooled RE2 (270 cases)
    # Prefix _event_group by suite so identical fault names across OB/SS/TT stay distinct groups
    re2_all["_oof_group"] = (
        re2_all["_suite"].astype(str) + "::" + re2_all["_event_group"].astype(str)
    )
    inc_meta = re2_all[["incident_id", "_oof_group"]].drop_duplicates().sort_values("incident_id")
    inc_ids = inc_meta["incident_id"].astype(str).tolist()
    groups = inc_meta["_oof_group"].astype(str).tolist()
    gkf = GroupKFold(n_splits=cfg.cv_folds)
    fold_map: dict[str, int] = {}
    for fi, (_, test_idx) in enumerate(gkf.split(inc_ids, groups=groups)):
        for idx in test_idx:
            fold_map[inc_ids[int(idx)]] = fi
    assert_no_group_overlap(inc_ids, groups, fold_map)

    folds = np.asarray([fold_map[str(i)] for i in re2_all["incident_id"]])
    p_lgb = np.zeros(len(re2_all), dtype="float64")
    p_plr = np.zeros(len(re2_all), dtype="float64")
    p_lst = np.zeros(len(re2_all), dtype="float64")
    vram_meta: dict[str, Any] = {}
    for fi in range(cfg.cv_folds):
        tr_df = re2_all.iloc[folds != fi].reset_index(drop=True)
        te_df = re2_all.iloc[folds == fi].reset_index(drop=True)
        x_tr = tr_df[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        y_tr = tr_df["_label"].to_numpy(dtype="int64")
        g_tr = tr_df["_oof_group"].to_numpy()
        x_te = te_df[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        p_lgb[folds == fi] = np.asarray(
            _make_lgbm_clf(cfg).fit(x_tr, y_tr).predict_proba(x_te), dtype="float64"
        )[:, 1]
        p_plr[folds == fi] = np.asarray(
            _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg).predict_proba(x_te), dtype="float64"
        )[:, 1]
        p_lst[folds == fi], vram_meta = _train_predict_listwise_fold(tr_df, te_df, shared_m)
        print(f"  Completed RE2 OOF fold {fi + 1}/{cfg.cv_folds} (test rows={len(te_df)})")

    re2_oof = re2_all[["incident_id", "candidate_service_id", "_label", "_suite"]].copy()
    re2_oof["p_lgbm"] = p_lgb
    re2_oof["p_platt_lr"] = p_plr
    re2_oof["p_m5b_listwise"] = p_lst
    re2_oof["prob_calibrated"] = (p_lgb + p_plr + p_lst) / 3.0
    re2_oof["score_source"] = "oof_re2_event_grouped_5fold"

    # 2. Fit pooled RE2 models & produce strictly zero-shot RE2->RE3 transfer predictions
    x_re2 = re2_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    y_re2 = re2_all["_label"].to_numpy(dtype="int64")
    g_re2 = re2_all["_oof_group"].to_numpy()
    x_re3 = re3_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    lgbm_full = _make_lgbm_clf(cfg).fit(x_re2, y_re2)
    plr_full = _fit_calibrated_lr(x_re2, y_re2, g_re2, cfg)
    r3_lgb = np.asarray(lgbm_full.predict_proba(x_re3), dtype="float64")[:, 1]
    r3_plr = np.asarray(plr_full.predict_proba(x_re3), dtype="float64")[:, 1]
    r3_lst, vram_re3 = _train_predict_listwise_fold(
        re2_all.reset_index(drop=True), re3_all.reset_index(drop=True), shared_m
    )

    re3_oof = re3_all[["incident_id", "candidate_service_id", "_label", "_suite"]].copy()
    re3_oof["p_lgbm"] = r3_lgb
    re3_oof["p_platt_lr"] = r3_plr
    re3_oof["p_m5b_listwise"] = r3_lst
    re3_oof["prob_calibrated"] = (r3_lgb + r3_plr + r3_lst) / 3.0
    re3_oof["score_source"] = "zero_shot_re2_to_re3"

    all_oof = pd.concat([re2_oof, re3_oof], ignore_index=True)

    art_dir = Path("artifacts/m5_prod_v1")
    art_dir.mkdir(parents=True, exist_ok=True)
    oof_path = art_dir / "oof_predictions.parquet"
    lgb_path = art_dir / "pooled_re2_lgbm.joblib"
    plr_path = art_dir / "pooled_re2_platt_lr.joblib"
    all_oof.to_parquet(oof_path, index=False)
    joblib.dump(lgbm_full, lgb_path)
    joblib.dump(plr_full, plr_path)

    per_suite: dict[str, dict[str, Any]] = {}
    for suite_name, g_s in all_oof.groupby("_suite", sort=True):
        per_suite[str(suite_name)] = {
            "score_source": str(g_s["score_source"].iloc[0]),
            "E6_lgbm": _score_subset(g_s, "p_lgbm"),
            "E6_platt_lr": _score_subset(g_s, "p_platt_lr"),
            "M5B_listwise_mlp": _score_subset(g_s, "p_m5b_listwise"),
            "M5C_tri_blend": _score_subset(g_s, "prob_calibrated"),
        }

    report: dict[str, Any] = {
        "experiment_id": "exp_m5_prod_oof_serving_bundle_v1",
        "model_version": "M5C_tri_blend_oof_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": int(all_oof["incident_id"].nunique()),
        "shared_e6_features": shared_e6,
        "shared_modality_dims": {k: len(v) for k, v in shared_m.items()},
        "runtime_meta": {"oof_last_fold": vram_meta, "re3_transfer": vram_re3},
        "overall_served_metrics": {
            "E6_lgbm": _score_subset(all_oof, "p_lgbm"),
            "E6_platt_lr": _score_subset(all_oof, "p_platt_lr"),
            "M5B_listwise_mlp": _score_subset(all_oof, "p_m5b_listwise"),
            "M5C_tri_blend": _score_subset(all_oof, "prob_calibrated"),
        },
        "re2_oof_metrics": {
            "M5C_tri_blend": _score_subset(re2_oof, "prob_calibrated"),
        },
        "re3_zero_shot_metrics": {
            "M5C_tri_blend": _score_subset(re3_oof, "prob_calibrated"),
        },
        "per_suite": per_suite,
        "artifact_sha256": {
            oof_path.name: sha256_file(oof_path),
            lgb_path.name: sha256_file(lgb_path),
            plr_path.name: sha256_file(plr_path),
        },
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }

    (art_dir / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    exp_out = Path("experiments/fusion/m5_prod_oof_v1/results.json")
    exp_out.parent.mkdir(parents=True, exist_ok=True)
    exp_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["overall_served_metrics"], indent=2))
    print(f"Saved gitignored bundle to {art_dir} and tracked summary to {exp_out}")


if __name__ == "__main__":
    main()
