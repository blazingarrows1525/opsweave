"""Milestone 19b: End-to-end leak-free k-NN baseline/schema shift-gating evaluation.

Uses strictly fault-independent pre-injection schema/baseline features (zero fault-amplitude
metrics, zero labels, zero suite/system identifiers):
  pool_size, n_metrics (med/std), log_norm_count (log1p med/max), trace_norm_spans
  (log1p med/max), topo_in_degree (med/std), topo_out_degree (med/std), has_logs, has_traces.

Evaluates:
1. 5-fold event-grouped RE2 OOF (270 faulty + 270 matched placebo) + RE2->RE3 zero-shot
   (90 faulty + 90 matched placebo) with pre-injection normal_call_count > 0 edges.
2. Unsupervised k-NN(k=5) shift detector vs naive mean |z| (RE2-vs-RE3 AUROC + per-suite rates).
3. Shift-gated blend switching p_tri_v2 (in-domain) -> neural-heavy blend (shifted), plus
   nested ADR-0011 healthy-window placebo calibration on the gated score itself!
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
SCHEMA_COLS = (
    "n_metrics",
    "log_norm_count",
    "trace_norm_spans",
    "topo_in_degree",
    "topo_out_degree",
    "has_logs",
    "has_traces",
)


def _mask_jsd(df: pd.DataFrame, min_count: int = 10) -> pd.DataFrame:
    out = df.copy()
    if {"log_template_jsd", "log_norm_count", "log_fault_count"} <= set(out.columns):
        ok = (out["log_norm_count"] >= min_count) & (out["log_fault_count"] >= min_count)
        out["log_template_jsd"] = out["log_template_jsd"].where(ok, 0.0)
    return out


def _placebo_edges(edges: pd.DataFrame) -> pd.DataFrame:
    sub = edges[edges["normal_call_count"].fillna(0) > 0].copy()
    sub["incident_id"] = sub["incident_id"].astype(str) + ":placebo"
    sub["faulty_call_count"] = sub["normal_call_count"]
    return sub


def _inc_schema_vecs(df: pd.DataFrame, cols: list[str]) -> tuple[list[str], np.ndarray]:
    inc_ids: list[str] = []
    rows: list[list[float]] = []
    for inc_id, g in df.groupby("incident_id", sort=True):
        inc_ids.append(str(inc_id))
        vec = [float(len(g))]
        for c in cols:
            vals = np.nan_to_num(g[c].to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0)
            if c.startswith("has_"):
                vec.append(float(np.mean(vals)))
            elif c in ("log_norm_count", "trace_norm_spans"):
                vec.append(float(np.log1p(max(0.0, float(np.median(vals))))))
                vec.append(float(np.log1p(max(0.0, float(np.max(vals))))))
            else:
                vec.append(float(np.median(vals)))
                vec.append(float(np.std(vals)))
        rows.append(vec)
    return inc_ids, np.asarray(rows, dtype="float64")


def _knn_shift_map(
    tr_df: pd.DataFrame, te_df: pd.DataFrame, cols: list[str], *, k: int = 5
) -> tuple[dict[str, float], float, float]:
    _, tr_v = _inc_schema_vecs(tr_df, cols)
    te_ids, te_v = _inc_schema_vecs(te_df, cols)
    mu = np.mean(tr_v, axis=0)
    sd = np.std(tr_v, axis=0)
    ok = sd > 1e-6
    z_tr = np.clip((tr_v[:, ok] - mu[ok]) / sd[ok], -10.0, 10.0)
    z_te = np.clip((te_v[:, ok] - mu[ok]) / sd[ok], -10.0, 10.0)
    d_tt = np.sqrt(np.maximum(0.0, ((z_tr[:, None, :] - z_tr[None, :, :]) ** 2).sum(axis=-1)))
    np.fill_diagonal(d_tt, np.inf)
    tr_knn = np.mean(np.sort(d_tt, axis=1)[:, :k], axis=1)
    d_te = np.sqrt(np.maximum(0.0, ((z_te[:, None, :] - z_tr[None, :, :]) ** 2).sum(axis=-1)))
    te_knn = np.mean(np.sort(d_te, axis=1)[:, :k], axis=1)
    q95 = float(np.quantile(tr_knn, 0.95))
    q99 = float(np.quantile(tr_knn, 0.99))
    return {i: float(v) for i, v in zip(te_ids, te_knn, strict=True)}, q95, q99


def _score_subset(df: pd.DataFrame, col: str) -> dict[str, Any]:
    rows: list[dict[str, float]] = []
    for _, g in df.groupby("incident_id", sort=True):
        pos = g[g["_label"] == 1]
        if pos.empty:
            continue
        gt = str(pos["candidate_service_id"].iloc[0])
        sc_map = {str(s): float(v) for s, v in zip(g["candidate_service_id"], g[col], strict=True)}
        rows.append(ranking_metrics_for_case(sc_map, gt))
    agg: dict[str, Any] = dict(aggregate_ranking_metrics(rows, bootstrap_samples=1000, seed=42))
    y_all = df["_label"].to_numpy(dtype="float64")
    p_all = np.clip(df[col].to_numpy(dtype="float64"), 0.0, 1.0)
    br = float(np.mean(y_all))
    bc = br * (1.0 - br)
    brier = float(brier_score_loss(y_all, p_all))
    agg["brier_score"] = round(brier, 6)
    agg["brier_skill_vs_const"] = round(1.0 - brier / bc, 4) if bc > 0 else 0.0
    agg["ece_10bin"] = expected_calibration_error(y_all, p_all, n_bins=10)
    return agg


def _quiet_thr(placebo_df: pd.DataFrame, col: str, alpha: float = 0.05) -> float:
    tops: list[float] = []
    for _, g in placebo_df.groupby("incident_id", sort=True):
        exc = float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else 0.0
        if exc < HEALTHY_EXCEEDANCE_THRESHOLD:
            tops.append(float(g[col].max()))
    return round(float(np.quantile(np.asarray(tops, dtype="float64"), 1.0 - alpha)), 6)


def _eval_gate(
    df: pd.DataFrame,
    col: str,
    min_top: float,
    quiet_thr: float,
    *,
    is_placebo: bool,
) -> dict[str, Any]:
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
            quiet_calibrated_min_top_score=quiet_thr,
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


def _apply_blends(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    lg = out["p_lgbm"].to_numpy(dtype="float64")
    pr = out["p_platt_lr"].to_numpy(dtype="float64")
    ls = out["p_listwise"].to_numpy(dtype="float64")
    gt = out["p_gat"].to_numpy(dtype="float64")
    sh = out["is_shifted_q95"].to_numpy(dtype="bool")
    tri = (lg + pr + ls) / 3.0
    neu = 0.5 * ls + 0.5 * gt
    out["p_tri_v2"] = tri
    out["p_neural_only"] = neu
    out["p_knn_gated_neural"] = np.where(sh, neu, tri)
    out["p_knn_gated_hybrid"] = np.where(sh, 0.20 * lg + 0.45 * ls + 0.35 * gt, tri)
    out["p_knn_gated_drop_lr"] = np.where(sh, 0.35 * lg + 0.65 * ls, tri)
    return out


def main() -> None:
    t0 = time.perf_counter()
    cfg = EvaluationConfig(
        experiment_id="exp_m19_baseline_schema_shift_gating_v1",
        data_config=Path("configs/data/rcaeval_re2ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob"),
        output_dir=Path("experiments/fusion/m19_baseline_shift_gating_v1"),
        artifacts_dir=Path("artifacts/m5_prod_v2"),
        cv_folds=5,
        random_seed=42,
    )
    re2_dfs = [
        _mask_jsd(pd.read_parquet(b / "multimodal_features.parquet"), 10).assign(_suite=ds)
        for ds, b in RE2_SPECS
    ]
    re3_dfs = [
        _mask_jsd(pd.read_parquet(b / "multimodal_features.parquet"), 10).assign(_suite=ds)
        for ds, b in RE3_SPECS
    ]
    re2_edges = pd.concat([pd.read_parquet(b / "observed_edges.parquet") for _, b in RE2_SPECS])
    re3_edges = pd.concat([pd.read_parquet(b / "observed_edges.parquet") for _, b in RE3_SPECS])
    re2_pl_e = _placebo_edges(re2_edges)
    re3_pl_e = _placebo_edges(re3_edges)
    re2_all = pd.concat(re2_dfs, ignore_index=True)
    re3_all = pd.concat(re3_dfs, ignore_index=True)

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
    schema_cols = [c for c in SCHEMA_COLS if c in common_cols]
    fault_classes = sorted(re2_all["_fault"].astype(str).unique().tolist())

    for c in shared_e6:
        if c not in pl_re2.columns:
            pl_re2[c] = 0.0
        if c not in pl_re3.columns:
            pl_re3[c] = 0.0

    # 1. RE2 5-fold event-grouped OOF + matched RE2 placebo OOF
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
    pl2_folds = np.asarray(
        [fold_map[str(i).removesuffix(":placebo")] for i in pl_re2["incident_id"]]
    )
    keep_cols = [
        "incident_id",
        "candidate_service_id",
        "_label",
        "_suite",
        "faulty_tp_rate",
        "has_logs",
        "has_traces",
    ]
    re2_p = {k: np.zeros(len(re2_all), dtype="float64") for k in ("lgbm", "plr", "lst", "gat")}
    pl2_p = {k: np.zeros(len(pl_re2), dtype="float64") for k in ("lgbm", "plr", "lst", "gat")}
    re2_knn = np.zeros(len(re2_all), dtype="float64")
    re2_sh = np.zeros(len(re2_all), dtype="bool")
    pl2_sh = np.zeros(len(pl_re2), dtype="bool")
    combo_cols = sorted(set(shared_e6) | {"incident_id", "candidate_service_id", "_label"})

    for fi in range(cfg.cv_folds):
        tr_df = re2_all.iloc[folds != fi].reset_index(drop=True)
        te_df = re2_all.iloc[folds == fi].reset_index(drop=True)
        te_pl = pl_re2.iloc[pl2_folds == fi].reset_index(drop=True)
        tr_ids = set(tr_df["incident_id"].astype(str))
        te_ids = set(te_df["incident_id"].astype(str))
        te_pl_ids = set(te_pl["incident_id"].astype(str))
        tr_e = re2_edges[re2_edges["incident_id"].astype(str).isin(tr_ids)]
        te_e = re2_edges[re2_edges["incident_id"].astype(str).isin(te_ids)]
        te_pl_e = re2_pl_e[re2_pl_e["incident_id"].astype(str).isin(te_pl_ids)]

        te_combo = pd.concat([te_df[combo_cols], te_pl[combo_cols]], ignore_index=True)
        te_combo_e = pd.concat([te_e, te_pl_e], ignore_index=True)
        nf = len(te_df)

        x_tr = tr_df[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        y_tr = tr_df["_label"].to_numpy(dtype="int64")
        g_tr = tr_df["_oof_group"].to_numpy()
        lgb = _make_lgbm_clf(cfg).fit(x_tr, y_tr)
        plr = _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg)
        x_te = te_df[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        x_pl = te_pl[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        re2_p["lgbm"][folds == fi] = np.asarray(lgb.predict_proba(x_te), dtype="float64")[:, 1]
        pl2_p["lgbm"][pl2_folds == fi] = np.asarray(lgb.predict_proba(x_pl), dtype="float64")[:, 1]
        re2_p["plr"][folds == fi] = np.asarray(plr.predict_proba(x_te), dtype="float64")[:, 1]
        pl2_p["plr"][pl2_folds == fi] = np.asarray(plr.predict_proba(x_pl), dtype="float64")[:, 1]

        lst_c, _ = _train_predict_listwise_fold(tr_df, te_combo, shared_m)
        gat_c, _, _ = train_predict_gat_multitask_fold(
            tr_df, te_combo, tr_e, te_combo_e, shared_m, fault_classes=fault_classes
        )
        re2_p["lst"][folds == fi] = lst_c[:nf]
        pl2_p["lst"][pl2_folds == fi] = lst_c[nf:]
        re2_p["gat"][folds == fi] = gat_c[:nf]
        pl2_p["gat"][pl2_folds == fi] = gat_c[nf:]

        km, q95, _ = _knn_shift_map(tr_df, te_combo, schema_cols, k=5)
        re2_knn[folds == fi] = np.asarray([km[str(i)] for i in te_df["incident_id"]])
        re2_sh[folds == fi] = re2_knn[folds == fi] > q95
        pl2_sh[pl2_folds == fi] = np.asarray(
            [km[str(i)] > q95 for i in te_pl["incident_id"]], dtype="bool"
        )
        print(f"  RE2 fold {fi + 1}/{cfg.cv_folds} done (kNN q95={q95:.3f})")

    # 2. Pooled RE2 -> RE3 faulty + RE3 placebo
    x_re2 = re2_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    y_re2 = re2_all["_label"].to_numpy(dtype="int64")
    g_re2 = re2_all["_oof_group"].to_numpy()
    lgb_full = _make_lgbm_clf(cfg).fit(x_re2, y_re2)
    plr_full = _fit_calibrated_lr(x_re2, y_re2, g_re2, cfg)

    re3_combo = pd.concat([re3_all[combo_cols], pl_re3[combo_cols]], ignore_index=True)
    re3_combo_e = pd.concat([re3_edges, re3_pl_e], ignore_index=True)
    n3 = len(re3_all)
    lst3_c, _ = _train_predict_listwise_fold(re2_all.reset_index(drop=True), re3_combo, shared_m)
    gat3_c, _, _ = train_predict_gat_multitask_fold(
        re2_all.reset_index(drop=True),
        re3_combo,
        re2_edges,
        re3_combo_e,
        shared_m,
        fault_classes=fault_classes,
    )
    km3, q95_3, q99_3 = _knn_shift_map(re2_all, re3_combo, schema_cols, k=5)

    re2_oof = re2_all[keep_cols].copy()
    re2_oof["p_lgbm"] = re2_p["lgbm"]
    re2_oof["p_platt_lr"] = re2_p["plr"]
    re2_oof["p_listwise"] = re2_p["lst"]
    re2_oof["p_gat"] = re2_p["gat"]
    re2_oof["knn_shift"] = re2_knn
    re2_oof["is_shifted_q95"] = re2_sh
    re2_oof = _apply_blends(re2_oof)

    re3_oof = re3_all[keep_cols].copy()
    x3 = re3_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    re3_oof["p_lgbm"] = np.asarray(lgb_full.predict_proba(x3), dtype="float64")[:, 1]
    re3_oof["p_platt_lr"] = np.asarray(plr_full.predict_proba(x3), dtype="float64")[:, 1]
    re3_oof["p_listwise"] = lst3_c[:n3]
    re3_oof["p_gat"] = gat3_c[:n3]
    re3_oof["knn_shift"] = np.asarray([km3[str(i)] for i in re3_all["incident_id"]])
    re3_oof["is_shifted_q95"] = re3_oof["knn_shift"] > q95_3
    re3_oof = _apply_blends(re3_oof)

    all_oof = pd.concat([re2_oof, re3_oof], ignore_index=True)

    pl2_out = pl_re2[keep_cols].copy()
    pl2_out["p_lgbm"] = pl2_p["lgbm"]
    pl2_out["p_platt_lr"] = pl2_p["plr"]
    pl2_out["p_listwise"] = pl2_p["lst"]
    pl2_out["p_gat"] = pl2_p["gat"]
    pl2_out["is_shifted_q95"] = pl2_sh
    pl2_out = _apply_blends(pl2_out)

    pl3_out = pl_re3[keep_cols].copy()
    xp3 = pl_re3[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    pl3_out["p_lgbm"] = np.asarray(lgb_full.predict_proba(xp3), dtype="float64")[:, 1]
    pl3_out["p_platt_lr"] = np.asarray(plr_full.predict_proba(xp3), dtype="float64")[:, 1]
    pl3_out["p_listwise"] = lst3_c[n3:]
    pl3_out["p_gat"] = gat3_c[n3:]
    pl3_out["is_shifted_q95"] = np.asarray(
        [km3[str(i)] > q95_3 for i in pl_re3["incident_id"]], dtype="bool"
    )
    pl3_out = _apply_blends(pl3_out)

    # Shift AUROC (strictly OOF for RE2 vs pooled->RE3)
    d2 = re2_oof.groupby("incident_id")["knn_shift"].first().to_numpy()
    d3 = re3_oof.groupby("incident_id")["knn_shift"].first().to_numpy()
    auroc = round(
        float(
            roc_auc_score(
                np.concatenate([np.zeros(len(d2)), np.ones(len(d3))]),
                np.concatenate([d2, d3]),
            )
        ),
        4,
    )

    models = (
        "p_tri_v2",
        "p_neural_only",
        "p_knn_gated_neural",
        "p_knn_gated_hybrid",
        "p_knn_gated_drop_lr",
    )
    cal_res: dict[str, Any] = {}
    for m in models:
        thr = _quiet_thr(pl2_out, m, alpha=0.05)
        # Rule A: global min_top=thr AND quiet_thr=0.746517 (matches M18b dual gate!)
        # Rule B: default min_top=0.35 AND quiet_thr=thr (quiet-only!)
        # Rule C: unified min_top=thr AND quiet_thr=thr (single threshold!)
        cal_res[m] = {
            "re2_quiet_thr_alpha05": thr,
            "rule_A_dual_min_thr_quiet_07465": {
                "re2_placebo_oof_270": _eval_gate(pl2_out, m, thr, 0.746517, is_placebo=True),
                "re3_placebo_zs_90": _eval_gate(pl3_out, m, thr, 0.746517, is_placebo=True),
                "re2_faulty_oof_270": _eval_gate(re2_oof, m, thr, 0.746517, is_placebo=False),
                "re3_faulty_zs_90": _eval_gate(re3_oof, m, thr, 0.746517, is_placebo=False),
            },
            "rule_B_quiet_only_min_035": {
                "re2_placebo_oof_270": _eval_gate(pl2_out, m, 0.35, thr, is_placebo=True),
                "re3_placebo_zs_90": _eval_gate(pl3_out, m, 0.35, thr, is_placebo=True),
                "re2_faulty_oof_270": _eval_gate(re2_oof, m, 0.35, thr, is_placebo=False),
                "re3_faulty_zs_90": _eval_gate(re3_oof, m, 0.35, thr, is_placebo=False),
            },
            "rule_C_unified_both_thr": {
                "re2_placebo_oof_270": _eval_gate(pl2_out, m, thr, thr, is_placebo=True),
                "re3_placebo_zs_90": _eval_gate(pl3_out, m, thr, thr, is_placebo=True),
                "re2_faulty_oof_270": _eval_gate(re2_oof, m, thr, thr, is_placebo=False),
                "re3_faulty_zs_90": _eval_gate(re3_oof, m, thr, thr, is_placebo=False),
            },
        }

    # Check within-RE2 suite-level OOF flag rates (sanity check against false triggering)
    re2_flag_by_suite = {
        str(s): round(float(g.groupby("incident_id")["is_shifted_q95"].first().mean()), 4)
        for s, g in re2_oof.groupby("_suite", sort=True)
    }
    re3_flag_by_suite = {
        str(s): round(float(g.groupby("incident_id")["is_shifted_q95"].first().mean()), 4)
        for s, g in re3_oof.groupby("_suite", sort=True)
    }

    report: dict[str, Any] = {
        "experiment_id": "exp_m19_baseline_schema_shift_gating_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2+RE3 (360 faulty + 360 placebo, schema/baseline kNN shift gate)",
        "incident_count": 720,
        "schema_cols": schema_cols,
        "shift_detector": {
            "method": "knn_euclidean_k5_standardized_schema_baseline",
            "oof_re2_vs_re3_auroc": auroc,
            "re2_to_re3_q95": round(q95_3, 4),
            "re2_to_re3_q99": round(q99_3, 4),
            "re2_flag_rate_by_suite": re2_flag_by_suite,
            "re3_flag_rate_by_suite": re3_flag_by_suite,
        },
        "overall_360": {m: _score_subset(all_oof, m) for m in models},
        "re2_oof_270": {m: _score_subset(re2_oof, m) for m in models},
        "re3_zs_90": {m: _score_subset(re3_oof, m) for m in models},
        "nested_adr0011_calibration": cal_res,
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }
    out = Path("experiments/fusion/m19_baseline_shift_gating_v1/results.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    print(f"Done in {report['runtime_seconds']}s | OOF kNN AUROC={auroc}")
    print("Flag rates RE2:", re2_flag_by_suite, "| RE3:", re3_flag_by_suite)
    print("\n=== RANKING: OVERALL 360 / RE2 270 / RE3 ZS 90 ===")
    for m in models:
        o, r2, r3 = report["overall_360"][m], report["re2_oof_270"][m], report["re3_zs_90"][m]
        print(
            f"  {m:20s}: 360={o['acc_at_1']:.4f} "
            f"(MRR={o['mrr']:.4f}, BSS={o['brier_skill_vs_const']:.4f}) | "
            f"RE2={r2['acc_at_1']:.4f} | RE3={r3['acc_at_1']:.4f}"
        )
    print("\n=== NESTED ADR-0011 PLACEBO CALIBRATION (RULES A / B / C) ===")
    for m in models:
        thr = cal_res[m]["re2_quiet_thr_alpha05"]
        print(f"  {m} (RE2 quiet q95={thr:.4f}):")
        for rname in (
            "rule_A_dual_min_thr_quiet_07465",
            "rule_B_quiet_only_min_035",
            "rule_C_unified_both_thr",
        ):
            a = cal_res[m][rname]
            print(
                f"    {rname:32s}: PL_RE2={a['re2_placebo_oof_270']['rate']:.4f} "
                f"PL_RE3={a['re3_placebo_zs_90']['rate']:.4f} | "
                f"RE2_ans={a['re2_faulty_oof_270']['rate']:.4f} "
                f"({a['re2_faulty_oof_270']['acc1_when_answered']:.4f}) | "
                f"RE3_ans={a['re3_faulty_zs_90']['rate']:.4f} "
                f"({a['re3_faulty_zs_90']['acc1_when_answered']:.4f})"
            )


if __name__ == "__main__":
    main()
