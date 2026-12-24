"""Milestone 18b/18c: Leak-free CrossModalGAT healthy-window placebo calibration,
unsupervised shift-aware blend gating, and LOFO multi-task ablation.

- Uses v2 sparse-JSD-masked schema (min_jsd_window_count=10, 69 shared E6 features).
- Builds placebo call graphs strictly from pre-injection `normal_call_count` in
  `observed_edges.parquet` (zero fault-window leakage).
- RE2 placebo windows are scored strictly out-of-fold matching their parent RE2 fold.
- ADR-0011 quiet thresholds (alpha=0.05) are fitted strictly on RE2 quiet placebo windows
  and evaluated zero-shot on RE3 placebo and all 360 faulty windows.
- Unsupervised covariate-shift gating uses per-incident clipped |z|-distance from the
  training fold's RE2 feature distribution (zero labels, zero dataset/system IDs).
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold

from opsweave.config.settings import EvaluationConfig
from opsweave.evaluation.metrics import (
    aggregate_ranking_metrics,
    expected_calibration_error,
    ranking_metrics_for_case,
)
from opsweave.evaluation.no_fault import wilson_interval
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf
from opsweave.evaluation.splits import assert_no_group_overlap
from opsweave.fusion.graph_attention import train_predict_gat_multitask_fold
from opsweave.fusion.m5c_hybrid import _train_predict_listwise_fold
from opsweave.fusion.multimodal_runner import _feature_groups
from opsweave.fusion.neural_ranker import _modality_split_cols
from opsweave.verification.verifier import (
    HEALTHY_EXCEEDANCE_THRESHOLD,
    evaluate_evidence_sufficiency,
)

RE2_SPECS = (
    ("RE2-OB", Path("experiments/fusion/re2ob_full_v1")),
    ("RE2-SS", Path("experiments/fusion/re2ss_full_v1")),
    ("RE2-TT", Path("experiments/fusion/re2tt_full_v1")),
)
RE3_SPECS = (
    ("RE3-OB", Path("experiments/fusion/re3ob_v1")),
    ("RE3-SS", Path("experiments/fusion/re3ss_v1")),
    ("RE3-TT", Path("experiments/fusion/re3tt_v1")),
)
PLACEBO_PATH = Path(
    "experiments/evaluation/e12_offline_multimodal_no_fault_v1/placebo_features.parquet"
)


def _mask_jsd(df: pd.DataFrame, min_count: int = 10) -> pd.DataFrame:
    out = df.copy()
    if {"log_template_jsd", "log_norm_count", "log_fault_count"} <= set(out.columns):
        ok = (out["log_norm_count"] >= min_count) & (out["log_fault_count"] >= min_count)
        out["log_template_jsd"] = out["log_template_jsd"].where(ok, 0.0)
    return out


def _placebo_edges_from_normal(edges: pd.DataFrame) -> pd.DataFrame:
    if edges.empty:
        return edges.copy()
    sub = edges[edges["normal_call_count"].fillna(0) > 0].copy()
    sub["incident_id"] = sub["incident_id"].astype(str) + ":placebo"
    sub["faulty_call_count"] = sub["normal_call_count"]
    return sub


def _shift_scores(
    tr_df: pd.DataFrame, te_df: pd.DataFrame, cols: list[str]
) -> tuple[np.ndarray, dict[str, float]]:
    """Compute unsupervised per-incident mean clipped |z| shift relative to tr_df."""
    x_tr = np.nan_to_num(tr_df[cols].to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0)
    mu = np.mean(x_tr, axis=0)
    sd = np.std(x_tr, axis=0)
    valid = sd > 1e-6

    def _per_inc(df: pd.DataFrame) -> dict[str, float]:
        x = np.nan_to_num(df[cols].to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0)
        z = np.clip(np.abs((x[:, valid] - mu[valid]) / sd[valid]), 0.0, 10.0)
        row_s = np.mean(z, axis=1)
        tmp = pd.DataFrame({"incident_id": df["incident_id"].astype(str), "_s": row_s})
        return {str(k): float(v) for k, v in tmp.groupby("incident_id")["_s"].mean().items()}

    tr_map = _per_inc(tr_df)
    te_map = _per_inc(te_df)
    tr_vals = np.asarray(list(tr_map.values()), dtype="float64")
    stats = {
        "q90": float(np.quantile(tr_vals, 0.90)),
        "q95": float(np.quantile(tr_vals, 0.95)),
        "q99": float(np.quantile(tr_vals, 0.99)),
    }
    te_arr = np.asarray([te_map[str(i)] for i in te_df["incident_id"]], dtype="float64")
    return te_arr, stats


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


def _quiet_threshold(placebo_df: pd.DataFrame, col: str, alpha: float = 0.05) -> tuple[float, int]:
    tops: list[float] = []
    for _, g in placebo_df.groupby("incident_id", sort=True):
        exc = float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else 0.0
        if exc < HEALTHY_EXCEEDANCE_THRESHOLD:
            tops.append(float(g[col].max()))
    thr = round(float(np.quantile(np.asarray(tops, dtype="float64"), 1.0 - alpha)), 6)
    return thr, len(tops)


def _eval_gate(df: pd.DataFrame, col: str, min_top: float, *, is_placebo: bool) -> dict[str, Any]:
    n = 0
    ans = 0
    ok = 0
    for _, g in df.groupby("incident_id", sort=True):
        n += 1
        mods = ["metrics"]
        if "has_logs" in g.columns and float(g["has_logs"].max()) > 0:
            mods.append("logs")
        if "has_traces" in g.columns and float(g["has_traces"].max()) > 0:
            mods.append("traces")
        exc = float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else 0.0
        ranked = sorted(
            zip(
                g["candidate_service_id"].astype(str).tolist(),
                g[col].to_numpy(dtype="float64").tolist(),
                strict=True,
            ),
            key=lambda x: (-x[1], x[0]),
        )
        dec = evaluate_evidence_sufficiency(
            ranked_candidates=ranked,
            modalities_present=mods,
            supporting_signal_count=len(mods),
            contradiction_count=0,
            incident_exceedance=exc,
            score_is_calibrated=True,
            min_top_score=min_top,
        )
        if dec.status == "SUPPORTED_HYPOTHESIS":
            ans += 1
            if not is_placebo:
                pos = g[g["_label"] == 1]
                if not pos.empty and ranked[0][0] == str(pos["candidate_service_id"].iloc[0]):
                    ok += 1
    out: dict[str, Any] = {
        "n": n,
        "supported": ans,
        "rate": round(ans / n, 4) if n else 0.0,
        "ci95": wilson_interval(ans, n),
    }
    if not is_placebo:
        out["acc1_when_answered"] = round(ok / ans, 4) if ans else 0.0
    return out


def _apply_shift_blends(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    lg = out["p_lgbm"].to_numpy(dtype="float64")
    pr = out["p_platt_lr"].to_numpy(dtype="float64")
    ls = out["p_listwise"].to_numpy(dtype="float64")
    gt = out["p_gat"].to_numpy(dtype="float64")
    sh = out["is_shifted_q95"].to_numpy(dtype="bool")
    out["p_tri_v2"] = (lg + pr + ls) / 3.0
    out["p_quad_v3"] = (lg + pr + ls + gt) / 4.0
    out["p_neural_only"] = 0.5 * ls + 0.5 * gt
    out["p_shift_tri"] = np.where(sh, 0.35 * lg + 0.65 * ls, (lg + pr + ls) / 3.0)
    out["p_shift_quad"] = np.where(sh, 0.20 * lg + 0.45 * ls + 0.35 * gt, (lg + pr + ls) / 3.0)
    return out


def main() -> None:
    t0 = time.perf_counter()
    cfg = EvaluationConfig(
        experiment_id="exp_m18_gat_placebo_and_shift_gating_v1",
        data_config=Path("configs/data/rcaeval_re2ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob"),
        output_dir=Path("experiments/fusion/m18_gat_placebo_shift_gating_v1"),
        artifacts_dir=Path("artifacts/m5_prod_v2"),
        cv_folds=5,
        random_seed=42,
    )

    re2_dfs, re2_edges_list = [], []
    for ds, base in RE2_SPECS:
        re2_dfs.append(
            _mask_jsd(pd.read_parquet(base / "multimodal_features.parquet"), 10).assign(_suite=ds)
        )
        ep = base / "observed_edges.parquet"
        if ep.exists():
            re2_edges_list.append(pd.read_parquet(ep))
    re3_dfs, re3_edges_list = [], []
    for ds, base in RE3_SPECS:
        re3_dfs.append(
            _mask_jsd(pd.read_parquet(base / "multimodal_features.parquet"), 10).assign(_suite=ds)
        )
        ep = base / "observed_edges.parquet"
        if ep.exists():
            re3_edges_list.append(pd.read_parquet(ep))

    re2_all = pd.concat(re2_dfs, ignore_index=True)
    re3_all = pd.concat(re3_dfs, ignore_index=True)
    re2_edges = pd.concat(re2_edges_list, ignore_index=True)
    re3_edges = pd.concat(re3_edges_list, ignore_index=True)
    re2_pl_edges = _placebo_edges_from_normal(re2_edges)
    re3_pl_edges = _placebo_edges_from_normal(re3_edges)

    pl_all = _mask_jsd(pd.read_parquet(PLACEBO_PATH), 10)
    pl_all["_label"] = 0
    pl_all["_suite"] = pl_all["dataset"].astype(str)
    pl_re2 = pl_all[pl_all["_suite"].str.startswith("RE2")].reset_index(drop=True)
    pl_re3 = pl_all[pl_all["_suite"].str.startswith("RE3")].reset_index(drop=True)

    common_cols = (set(re2_all.columns) & set(re3_all.columns)) - {"_suite", "_oof_group"}
    for f in [*re2_dfs, *re3_dfs]:
        common_cols &= set(f.columns)
    shared_e6 = sorted(_feature_groups(sorted(common_cols))["E6_all_plus_topology"])
    shared_m = _modality_split_cols(sorted(common_cols))
    shift_cols = [
        c
        for c in shared_e6
        if not c.startswith("has_")
        and not c.endswith("_rank_pct")
        and not c.endswith("_rel_max")
        and not c.endswith("_rel_z")
    ]
    fault_classes = sorted(re2_all["_fault"].astype(str).unique().tolist())

    # Align placebo columns cleanly to shared_e6
    for c in shared_e6:
        if c not in pl_re2.columns:
            pl_re2[c] = 0.0
        if c not in pl_re3.columns:
            pl_re3[c] = 0.0

    # 1. 5-fold event-grouped RE2 OOF (scoring BOTH faulty RE2 & matched healthy RE2 placebo OOF!)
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
    pl_re2_folds = np.asarray(
        [fold_map[str(i).removesuffix(":placebo")] for i in pl_re2["incident_id"]]
    )

    re2_res = {k: np.zeros(len(re2_all), dtype="float64") for k in ("lgbm", "plr", "lst", "gat")}
    pl2_res = {k: np.zeros(len(pl_re2), dtype="float64") for k in ("lgbm", "plr", "lst", "gat")}
    re2_shift = np.zeros(len(re2_all), dtype="float64")
    re2_shifted_q95 = np.zeros(len(re2_all), dtype="bool")

    for fi in range(cfg.cv_folds):
        tr_df = re2_all.iloc[folds != fi].reset_index(drop=True)
        te_df = re2_all.iloc[folds == fi].reset_index(drop=True)
        te_pl = pl_re2.iloc[pl_re2_folds == fi].reset_index(drop=True)
        tr_ids = set(tr_df["incident_id"].astype(str))
        te_ids = set(te_df["incident_id"].astype(str))
        te_pl_ids = set(te_pl["incident_id"].astype(str))
        tr_e = re2_edges[re2_edges["incident_id"].astype(str).isin(tr_ids)]
        te_e = re2_edges[re2_edges["incident_id"].astype(str).isin(te_ids)]
        te_pl_e = re2_pl_edges[re2_pl_edges["incident_id"].astype(str).isin(te_pl_ids)]

        # Combined eval frame for neural models (faulty + matched healthy placebo)
        combo_cols = sorted(set(shared_e6) | {"incident_id", "candidate_service_id", "_label"})
        te_combo = pd.concat([te_df[combo_cols], te_pl[combo_cols]], ignore_index=True)
        te_combo_e = pd.concat([te_e, te_pl_e], ignore_index=True)
        nf = len(te_df)

        x_tr = tr_df[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        y_tr = tr_df["_label"].to_numpy(dtype="int64")
        g_tr = tr_df["_oof_group"].to_numpy()
        x_te = te_df[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        x_pl = te_pl[shared_e6].fillna(0.0).to_numpy(dtype="float64")

        lgb = _make_lgbm_clf(cfg).fit(x_tr, y_tr)
        plr = _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg)
        re2_res["lgbm"][folds == fi] = np.asarray(lgb.predict_proba(x_te), dtype="float64")[:, 1]
        pl2_res["lgbm"][pl_re2_folds == fi] = np.asarray(lgb.predict_proba(x_pl), dtype="float64")[
            :, 1
        ]
        re2_res["plr"][folds == fi] = np.asarray(plr.predict_proba(x_te), dtype="float64")[:, 1]
        pl2_res["plr"][pl_re2_folds == fi] = np.asarray(plr.predict_proba(x_pl), dtype="float64")[
            :, 1
        ]

        lst_c, _ = _train_predict_listwise_fold(tr_df, te_combo, shared_m)
        gat_c, _, gat_meta = train_predict_gat_multitask_fold(
            tr_df, te_combo, tr_e, te_combo_e, shared_m, fault_classes=fault_classes
        )
        re2_res["lst"][folds == fi] = lst_c[:nf]
        pl2_res["lst"][pl_re2_folds == fi] = lst_c[nf:]
        re2_res["gat"][folds == fi] = gat_c[:nf]
        pl2_res["gat"][pl_re2_folds == fi] = gat_c[nf:]

        sh_arr, sh_stats = _shift_scores(tr_df, te_df, shift_cols)
        re2_shift[folds == fi] = sh_arr
        re2_shifted_q95[folds == fi] = sh_arr > sh_stats["q95"]
        print(f"  RE2 OOF+Placebo fold {fi + 1}/{cfg.cv_folds} done (device={gat_meta['device']})")

    # 2. Pooled RE2 -> Zero-shot RE3 faulty + RE3 placebo
    x_re2 = re2_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    y_re2 = re2_all["_label"].to_numpy(dtype="int64")
    g_re2 = re2_all["_oof_group"].to_numpy()
    lgb_full = _make_lgbm_clf(cfg).fit(x_re2, y_re2)
    plr_full = _fit_calibrated_lr(x_re2, y_re2, g_re2, cfg)

    combo_cols = sorted(set(shared_e6) | {"incident_id", "candidate_service_id", "_label"})
    re3_combo = pd.concat([re3_all[combo_cols], pl_re3[combo_cols]], ignore_index=True)
    re3_combo_e = pd.concat([re3_edges, re3_pl_edges], ignore_index=True)
    n3 = len(re3_all)

    lst3_c, _ = _train_predict_listwise_fold(re2_all.reset_index(drop=True), re3_combo, shared_m)
    gat3_c, _, gat3_meta = train_predict_gat_multitask_fold(
        re2_all.reset_index(drop=True),
        re3_combo,
        re2_edges,
        re3_combo_e,
        shared_m,
        fault_classes=fault_classes,
    )
    re3_sh, re3_sh_stats = _shift_scores(re2_all, re3_all, shift_cols)

    # Assemble DataFrames
    re2_oof = re2_all[
        [
            "incident_id",
            "candidate_service_id",
            "_label",
            "_suite",
            "faulty_tp_rate",
            "has_logs",
            "has_traces",
        ]
    ].copy()
    re2_oof["p_lgbm"] = re2_res["lgbm"]
    re2_oof["p_platt_lr"] = re2_res["plr"]
    re2_oof["p_listwise"] = re2_res["lst"]
    re2_oof["p_gat"] = re2_res["gat"]
    re2_oof["shift_score"] = re2_shift
    re2_oof["is_shifted_q95"] = re2_shifted_q95
    re2_oof = _apply_shift_blends(re2_oof)

    re3_oof = re3_all[
        [
            "incident_id",
            "candidate_service_id",
            "_label",
            "_suite",
            "faulty_tp_rate",
            "has_logs",
            "has_traces",
        ]
    ].copy()
    re3_oof["p_lgbm"] = np.asarray(
        lgb_full.predict_proba(re3_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")),
        dtype="float64",
    )[:, 1]
    re3_oof["p_platt_lr"] = np.asarray(
        plr_full.predict_proba(re3_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")),
        dtype="float64",
    )[:, 1]
    re3_oof["p_listwise"] = lst3_c[:n3]
    re3_oof["p_gat"] = gat3_c[:n3]
    re3_oof["shift_score"] = re3_sh
    re3_oof["is_shifted_q95"] = re3_sh > re3_sh_stats["q95"]
    re3_oof = _apply_shift_blends(re3_oof)

    all_oof = pd.concat([re2_oof, re3_oof], ignore_index=True)

    pl2_out = pl_re2[
        [
            "incident_id",
            "candidate_service_id",
            "_label",
            "_suite",
            "faulty_tp_rate",
            "has_logs",
            "has_traces",
        ]
    ].copy()
    pl2_out["p_lgbm"] = pl2_res["lgbm"]
    pl2_out["p_platt_lr"] = pl2_res["plr"]
    pl2_out["p_listwise"] = pl2_res["lst"]
    pl2_out["p_gat"] = pl2_res["gat"]
    pl2_out["p_tri_v2"] = (pl2_out["p_lgbm"] + pl2_out["p_platt_lr"] + pl2_out["p_listwise"]) / 3.0
    pl2_out["p_quad_v3"] = (
        pl2_out["p_lgbm"] + pl2_out["p_platt_lr"] + pl2_out["p_listwise"] + pl2_out["p_gat"]
    ) / 4.0

    pl3_out = pl_re3[
        [
            "incident_id",
            "candidate_service_id",
            "_label",
            "_suite",
            "faulty_tp_rate",
            "has_logs",
            "has_traces",
        ]
    ].copy()
    pl3_out["p_lgbm"] = np.asarray(
        lgb_full.predict_proba(pl_re3[shared_e6].fillna(0.0).to_numpy(dtype="float64")),
        dtype="float64",
    )[:, 1]
    pl3_out["p_platt_lr"] = np.asarray(
        plr_full.predict_proba(pl_re3[shared_e6].fillna(0.0).to_numpy(dtype="float64")),
        dtype="float64",
    )[:, 1]
    pl3_out["p_listwise"] = lst3_c[n3:]
    pl3_out["p_gat"] = gat3_c[n3:]
    pl3_out["p_tri_v2"] = (pl3_out["p_lgbm"] + pl3_out["p_platt_lr"] + pl3_out["p_listwise"]) / 3.0
    pl3_out["p_quad_v3"] = (
        pl3_out["p_lgbm"] + pl3_out["p_platt_lr"] + pl3_out["p_listwise"] + pl3_out["p_gat"]
    ) / 4.0

    # Nested ADR-0011 healthy-window calibration (strictly RE2 quiet -> zero-shot RE3!)
    cal_models = ("p_lgbm", "p_platt_lr", "p_listwise", "p_gat", "p_tri_v2", "p_quad_v3")
    adr0011: dict[str, Any] = {}
    for m in cal_models:
        thr, quiet_n = _quiet_threshold(pl2_out, m, alpha=0.05)
        adr0011[m] = {
            "re2_quiet_n": quiet_n,
            "re2_quiet_thr_alpha05": thr,
            "re2_placebo_oof_270": _eval_gate(pl2_out, m, thr, is_placebo=True),
            "re3_placebo_zs_90": _eval_gate(pl3_out, m, thr, is_placebo=True),
            "re2_faulty_oof_270": _eval_gate(re2_oof, m, thr, is_placebo=False),
            "re3_faulty_zs_90": _eval_gate(re3_oof, m, thr, is_placebo=False),
        }

    # Unsupervised shift detector AUROC (RE2 vs RE3 incident-level)
    inc_sh2 = re2_oof.groupby("incident_id")["shift_score"].first().to_numpy()
    inc_sh3 = re3_oof.groupby("incident_id")["shift_score"].first().to_numpy()
    y_dom = np.concatenate([np.zeros(len(inc_sh2)), np.ones(len(inc_sh3))])
    s_dom = np.concatenate([inc_sh2, inc_sh3])
    shift_auroc = round(float(roc_auc_score(y_dom, s_dom)), 4)

    # 3. Quick LOFO ablation: CrossModalGAT multi-task weight 0.25 vs 0.0 on hardest faults
    lofo_ablation: dict[str, Any] = {}
    for held_fault in ("loss", "delay"):
        tr_df = re2_all[re2_all["_fault"].astype(str) != held_fault].reset_index(drop=True)
        te_df = re2_all[re2_all["_fault"].astype(str) == held_fault].reset_index(drop=True)
        tr_ids = set(tr_df["incident_id"].astype(str))
        te_ids = set(te_df["incident_id"].astype(str))
        tr_e = re2_edges[re2_edges["incident_id"].astype(str).isin(tr_ids)]
        te_e = re2_edges[re2_edges["incident_id"].astype(str).isin(te_ids)]
        tr_classes = sorted(tr_df["_fault"].astype(str).unique().tolist())
        row_d: dict[str, Any] = {}
        for mw in (0.25, 0.0):
            pg, _, _ = train_predict_gat_multitask_fold(
                tr_df,
                te_df,
                tr_e,
                te_e,
                shared_m,
                fault_classes=tr_classes if mw > 0 else None,
                multitask_weight=mw,
            )
            tmp = te_df[["incident_id", "candidate_service_id", "_label"]].copy()
            tmp["p"] = pg
            sc = _score_subset(tmp, "p")
            row_d[f"mt_weight_{mw}"] = {
                "acc_at_1": sc["acc_at_1"],
                "acc_at_3": sc["acc_at_3"],
                "mrr": sc["mrr"],
            }
        lofo_ablation[held_fault] = row_d
        print(f"  LOFO ablation '{held_fault}': {row_d}")

    blend_models = ("p_tri_v2", "p_quad_v3", "p_neural_only", "p_shift_tri", "p_shift_quad")
    report: dict[str, Any] = {
        "experiment_id": "exp_m18_gat_placebo_and_shift_gating_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT (360 faulty + 360 placebo)",
        "incident_count": 720,
        "shared_e6_feature_count": len(shared_e6),
        "shift_feature_count": len(shift_cols),
        "placebo_edge_source": "observed_edges.parquet normal_call_count > 0 (pre-injection)",
        "shift_detector": {
            "re2_vs_re3_auroc": shift_auroc,
            "re2_shifted_rate_q95": round(
                float(re2_oof.groupby("incident_id")["is_shifted_q95"].first().mean()), 4
            ),
            "re3_shifted_rate_q95": round(
                float(re3_oof.groupby("incident_id")["is_shifted_q95"].first().mean()), 4
            ),
            "re2_to_re3_threshold_q95": round(re3_sh_stats["q95"], 4),
        },
        "shift_gating_overall_360": {m: _score_subset(all_oof, m) for m in blend_models},
        "shift_gating_re2_oof_270": {m: _score_subset(re2_oof, m) for m in blend_models},
        "shift_gating_re3_zs_90": {m: _score_subset(re3_oof, m) for m in blend_models},
        "nested_adr0011_placebo_calibration": adr0011,
        "gat_lofo_multitask_ablation": lofo_ablation,
        "runtime_meta": {"re3_transfer": gat3_meta},
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }
    out = Path("experiments/fusion/m18_gat_placebo_shift_gating_v1/results.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    print(f"\nDone in {report['runtime_seconds']}s | shift AUROC={shift_auroc}")
    print("Shift flagged rates:", report["shift_detector"])
    print("\n=== SHIFT GATING: OVERALL 360 / RE2 270 / RE3 ZS 90 ===")
    for m in blend_models:
        o = report["shift_gating_overall_360"][m]
        r2 = report["shift_gating_re2_oof_270"][m]
        r3 = report["shift_gating_re3_zs_90"][m]
        print(
            f"  {m:14s}: 360={o['acc_at_1']:.4f} "
            f"(MRR={o['mrr']:.4f}, BSS={o['brier_skill_vs_const']:.4f}) | "
            f"RE2={r2['acc_at_1']:.4f} | RE3={r3['acc_at_1']:.4f}"
        )
    print("\n=== NESTED ADR-0011 HEALTHY PLACEBO CALIBRATION (RE2 quiet -> RE3 ZS) ===")
    for m in cal_models:
        a = adr0011[m]
        print(
            f"  {m:11s} thr={a['re2_quiet_thr_alpha05']:.4f} | "
            f"PL_RE2={a['re2_placebo_oof_270']['rate']:.4f} "
            f"({a['re2_placebo_oof_270']['supported']}/270) | "
            f"PL_RE3={a['re3_placebo_zs_90']['rate']:.4f} "
            f"({a['re3_placebo_zs_90']['supported']}/90) | "
            f"RE2_ans={a['re2_faulty_oof_270']['rate']:.4f} "
            f"(acc={a['re2_faulty_oof_270']['acc1_when_answered']:.4f}) | "
            f"RE3_ans={a['re3_faulty_zs_90']['rate']:.4f} "
            f"(acc={a['re3_faulty_zs_90']['acc1_when_answered']:.4f})"
        )


if __name__ == "__main__":
    main()
