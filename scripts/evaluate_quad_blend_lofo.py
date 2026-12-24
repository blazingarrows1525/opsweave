"""Milestone 16a: Leak-free CrossModalGAT + M5D Quad-Blend challenger & Multimodal LOFO evaluation.

Runs on the sparse-JSD-masked (min_count=10) v2 schema across all 360 faulty + 360 placebo
RE2/RE3 windows with observed non-causal call edges (observed_edges.parquet):
1. 5-fold event-grouped RE2 OOF (270) + zero-shot RE2->RE3 transfer (90).
2. Strict Leave-One-Fault-Out (LOFO) across all 6 RE2 infra fault classes
   (cpu/mem/disk/delay/loss/socket).
3. Exploratory ADR-0011 fault coverage using RE2 quiet E6_lgbm threshold.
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


def _quiet_threshold(placebo_df: pd.DataFrame, score_col: str, alpha: float = 0.05) -> float:
    tops: list[float] = []
    for _, g in placebo_df.groupby("incident_id", sort=True):
        exc = float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else 0.0
        if exc < HEALTHY_EXCEEDANCE_THRESHOLD:
            tops.append(float(g[score_col].max()))
    return (
        round(float(np.quantile(np.asarray(tops, dtype="float64"), 1.0 - alpha)), 6)
        if tops
        else 0.5
    )


def _fault_cov(df: pd.DataFrame, score_col: str, min_top: float) -> dict[str, Any]:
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
                g[score_col].to_numpy(dtype="float64").tolist(),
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
            pos = g[g["_label"] == 1]
            if not pos.empty and ranked[0][0] == str(pos["candidate_service_id"].iloc[0]):
                ok += 1
    return {
        "n": n,
        "supported": ans,
        "rate": round(ans / n, 4) if n else 0.0,
        "ci95": wilson_interval(ans, n),
        "acc1_when_answered": round(ok / ans, 4) if ans else 0.0,
    }


def main() -> None:
    t0 = time.perf_counter()
    cfg = EvaluationConfig(
        experiment_id="exp_m5d_quad_blend_and_lofo_v1",
        data_config=Path("configs/data/rcaeval_re2ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob"),
        output_dir=Path("experiments/fusion/m5d_quad_blend_lofo_v1"),
        artifacts_dir=Path("artifacts/m5_prod_v3_challenger"),
        cv_folds=5,
        random_seed=42,
    )

    re2_dfs = []
    re2_edges_list = []
    for ds, base in RE2_SPECS:
        re2_dfs.append(
            _mask_jsd(pd.read_parquet(base / "multimodal_features.parquet"), 10).assign(_suite=ds)
        )
        ep = base / "observed_edges.parquet"
        if ep.exists():
            re2_edges_list.append(pd.read_parquet(ep))
    re3_dfs = []
    re3_edges_list = []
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
    pl_all = _mask_jsd(pd.read_parquet(PLACEBO_PATH), 10)

    common_cols = (set(re2_all.columns) & set(re3_all.columns)) - {"_suite", "_oof_group"}
    for f in [*re2_dfs, *re3_dfs]:
        common_cols &= set(f.columns)
    shared_e6 = sorted(_feature_groups(sorted(common_cols))["E6_all_plus_topology"])
    shared_m = _modality_split_cols(sorted(common_cols))
    fault_classes = sorted(re2_all["_fault"].astype(str).unique().tolist())
    print(
        f"Shared E6={len(shared_e6)} | Fault classes={fault_classes} | "
        f"Edges RE2={len(re2_edges)} RE3={len(re3_edges)}"
    )

    # 1. 5-fold event-grouped RE2 OOF (including CrossModalGAT!)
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
    p_gat = np.zeros(len(re2_all), dtype="float64")
    gat_meta: dict[str, Any] = {}
    for fi in range(cfg.cv_folds):
        tr_df = re2_all.iloc[folds != fi].reset_index(drop=True)
        te_df = re2_all.iloc[folds == fi].reset_index(drop=True)
        tr_ids = set(tr_df["incident_id"].astype(str))
        te_ids = set(te_df["incident_id"].astype(str))
        tr_e = re2_edges[re2_edges["incident_id"].astype(str).isin(tr_ids)]
        te_e = re2_edges[re2_edges["incident_id"].astype(str).isin(te_ids)]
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
        p_lst[folds == fi], _ = _train_predict_listwise_fold(tr_df, te_df, shared_m)
        p_gat[folds == fi], _, gat_meta = train_predict_gat_multitask_fold(
            tr_df, te_df, tr_e, te_e, shared_m, fault_classes=fault_classes
        )
        print(f"  RE2 OOF fold {fi + 1}/{cfg.cv_folds} complete (device={gat_meta.get('device')})")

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
    re2_oof["p_lgbm"] = p_lgb
    re2_oof["p_platt_lr"] = p_plr
    re2_oof["p_listwise"] = p_lst
    re2_oof["p_gat"] = p_gat
    re2_oof["p_tri_v2"] = (p_lgb + p_plr + p_lst) / 3.0
    re2_oof["p_quad_v3"] = (p_lgb + p_plr + p_lst + p_gat) / 4.0
    re2_oof["p_lgbm_gat"] = 0.5 * p_lgb + 0.5 * p_gat
    re2_oof["score_source"] = "oof_re2_event_grouped_5fold"

    # 2. Pooled RE2 -> zero-shot RE3 transfer
    x_re2 = re2_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    y_re2 = re2_all["_label"].to_numpy(dtype="int64")
    g_re2 = re2_all["_oof_group"].to_numpy()
    x_re3 = re3_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    lgbm_full = _make_lgbm_clf(cfg).fit(x_re2, y_re2)
    plr_full = _fit_calibrated_lr(x_re2, y_re2, g_re2, cfg)
    r3_lgb = np.asarray(lgbm_full.predict_proba(x_re3), dtype="float64")[:, 1]
    r3_plr = np.asarray(plr_full.predict_proba(x_re3), dtype="float64")[:, 1]
    r3_lst, _ = _train_predict_listwise_fold(
        re2_all.reset_index(drop=True), re3_all.reset_index(drop=True), shared_m
    )
    r3_gat, _, gat_re3_meta = train_predict_gat_multitask_fold(
        re2_all.reset_index(drop=True),
        re3_all.reset_index(drop=True),
        re2_edges,
        re3_edges,
        shared_m,
        fault_classes=fault_classes,
    )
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
    re3_oof["p_lgbm"] = r3_lgb
    re3_oof["p_platt_lr"] = r3_plr
    re3_oof["p_listwise"] = r3_lst
    re3_oof["p_gat"] = r3_gat
    re3_oof["p_tri_v2"] = (r3_lgb + r3_plr + r3_lst) / 3.0
    re3_oof["p_quad_v3"] = (r3_lgb + r3_plr + r3_lst + r3_gat) / 4.0
    re3_oof["p_lgbm_gat"] = 0.5 * r3_lgb + 0.5 * r3_gat
    re3_oof["score_source"] = "zero_shot_re2_to_re3"

    all_oof = pd.concat([re2_oof, re3_oof], ignore_index=True)

    # 3. Strict Leave-One-Fault-Out (LOFO) across all 6 RE2 infra fault types
    lofo_parts: list[pd.DataFrame] = []
    for held_fault in fault_classes:
        tr_df = re2_all[re2_all["_fault"].astype(str) != held_fault].reset_index(drop=True)
        te_df = re2_all[re2_all["_fault"].astype(str) == held_fault].reset_index(drop=True)
        tr_ids = set(tr_df["incident_id"].astype(str))
        te_ids = set(te_df["incident_id"].astype(str))
        tr_e = re2_edges[re2_edges["incident_id"].astype(str).isin(tr_ids)]
        te_e = re2_edges[re2_edges["incident_id"].astype(str).isin(te_ids)]
        tr_classes = sorted(tr_df["_fault"].astype(str).unique().tolist())

        x_tr = tr_df[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        y_tr = tr_df["_label"].to_numpy(dtype="int64")
        g_tr = tr_df["_oof_group"].to_numpy()
        x_te = te_df[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        pl = np.asarray(_make_lgbm_clf(cfg).fit(x_tr, y_tr).predict_proba(x_te), dtype="float64")[
            :, 1
        ]
        pr = np.asarray(
            _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg).predict_proba(x_te), dtype="float64"
        )[:, 1]
        ps, _ = _train_predict_listwise_fold(tr_df, te_df, shared_m)
        pg, _, _ = train_predict_gat_multitask_fold(
            tr_df, te_df, tr_e, te_e, shared_m, fault_classes=tr_classes
        )
        part = te_df[["incident_id", "candidate_service_id", "_label", "_suite", "_fault"]].copy()
        part["p_lgbm"] = pl
        part["p_platt_lr"] = pr
        part["p_listwise"] = ps
        part["p_gat"] = pg
        part["p_tri_v2"] = (pl + pr + ps) / 3.0
        part["p_quad_v3"] = (pl + pr + ps + pg) / 4.0
        lofo_parts.append(part)
        print(f"  LOFO held-out fault '{held_fault}' complete (rows={len(te_df)})")

    lofo_all = pd.concat(lofo_parts, ignore_index=True)
    lofo_by_fault: dict[str, dict[str, Any]] = {}
    for flt, g_f in lofo_all.groupby("_fault", sort=True):
        lofo_by_fault[str(flt)] = {
            m: _score_subset(g_f, m)["acc_at_1"]
            for m in ("p_lgbm", "p_platt_lr", "p_listwise", "p_gat", "p_tri_v2", "p_quad_v3")
        }

    # Quiet placebo threshold from RE2 for ADR-0011 coverage check on LGBM & tri/quad blends
    pl_re2 = pl_all[pl_all["dataset"].str.startswith("RE2")].copy()
    x_pl = pl_re2.reindex(columns=shared_e6, fill_value=0.0).fillna(0.0).to_numpy(dtype="float64")
    pl_re2["p_lgbm"] = np.asarray(lgbm_full.predict_proba(x_pl), dtype="float64")[:, 1]
    thr_lgbm = _quiet_threshold(pl_re2, "p_lgbm", alpha=0.05)

    models = ("p_lgbm", "p_platt_lr", "p_listwise", "p_gat", "p_tri_v2", "p_quad_v3", "p_lgbm_gat")
    per_suite = {
        str(s): {
            "score_source": str(g["score_source"].iloc[0]),
            **{
                m: _score_subset(g, m)
                for m in ("p_lgbm", "p_listwise", "p_gat", "p_tri_v2", "p_quad_v3")
            },
        }
        for s, g in all_oof.groupby("_suite", sort=True)
    }

    report: dict[str, Any] = {
        "experiment_id": "exp_m5d_quad_blend_and_lofo_v1",
        "model_version": "M5D_quad_blend_oof_v3_challenger",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": int(all_oof["incident_id"].nunique()),
        "shared_e6_feature_count": len(shared_e6),
        "runtime_meta": {"oof_last_fold": gat_meta, "re3_transfer": gat_re3_meta},
        "overall_served_360": {m: _score_subset(all_oof, m) for m in models},
        "re2_oof_270": {m: _score_subset(re2_oof, m) for m in models},
        "re3_zero_shot_90": {m: _score_subset(re3_oof, m) for m in models},
        "lofo_re2_270": {
            "pooled": {
                m: _score_subset(lofo_all, m)
                for m in ("p_lgbm", "p_platt_lr", "p_listwise", "p_gat", "p_tri_v2", "p_quad_v3")
            },
            "acc_at_1_by_held_out_fault": lofo_by_fault,
        },
        "adr0011_fault_coverage": {
            "lgbm_re2_quiet_thr_alpha05": thr_lgbm,
            "tri_v2_360": _fault_cov(all_oof, "p_tri_v2", thr_lgbm),
            "quad_v3_360": _fault_cov(all_oof, "p_quad_v3", thr_lgbm),
        },
        "per_suite": per_suite,
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }

    # Save candidate artifact only if challenger beats tri_v2 on overall Acc@1 OR Brier/MRR cleanly
    tri_acc = float(report["overall_served_360"]["p_tri_v2"]["acc_at_1"])
    quad_acc = float(report["overall_served_360"]["p_quad_v3"]["acc_at_1"])
    promoted = quad_acc > tri_acc
    report["promoted_over_m5_prod_v2"] = promoted
    if promoted:
        art = Path("artifacts/m5_prod_v3")
        art.mkdir(parents=True, exist_ok=True)
        oof_p = art / "oof_predictions.parquet"
        out_df = all_oof.copy()
        out_df["prob_calibrated"] = out_df["p_quad_v3"]
        out_df.to_parquet(oof_p, index=False)
        lgb_p = art / "pooled_re2_lgbm.joblib"
        plr_p = art / "pooled_re2_platt_lr.joblib"
        joblib.dump(lgbm_full, lgb_p)
        joblib.dump(plr_full, plr_p)
        man = {
            "model_version": "M5D_quad_blend_oof_v3_gat_jsd10",
            "shared_e6_features": shared_e6,
            "artifact_sha256": {
                oof_p.name: sha256_file(oof_p),
                lgb_p.name: sha256_file(lgb_p),
                plr_p.name: sha256_file(plr_p),
            },
        }
        (art / "manifest.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")

    out_p = Path("experiments/fusion/m5d_quad_blend_lofo_v1/results.json")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print("\n=== OVERALL 360 (v2 tri vs v3 quad + GAT) ===")
    for m in models:
        r = report["overall_served_360"][m]
        print(
            f"  {m:12s}: Acc@1={r['acc_at_1']:.4f} Acc@3={r['acc_at_3']:.4f} "
            f"MRR={r['mrr']:.4f} BSS={r['brier_skill_vs_const']:.4f} ECE={r['ece_10bin']:.5f}"
        )
    print("\n=== RE3 ZERO-SHOT (90) ===")
    for m in ("p_lgbm", "p_listwise", "p_gat", "p_tri_v2", "p_quad_v3", "p_lgbm_gat"):
        print(
            f"  {m:12s}: Acc@1={report['re3_zero_shot_90'][m]['acc_at_1']:.4f} "
            f"MRR={report['re3_zero_shot_90'][m]['mrr']:.4f}"
        )
    print("\n=== LOFO RE2 (270, unseen fault class) ===")
    for m in ("p_lgbm", "p_listwise", "p_gat", "p_tri_v2", "p_quad_v3"):
        print(
            f"  {m:12s}: Acc@1={report['lofo_re2_270']['pooled'][m]['acc_at_1']:.4f} "
            f"MRR={report['lofo_re2_270']['pooled'][m]['mrr']:.4f}"
        )
    print("  promoted:", promoted, "| runtime:", report["runtime_seconds"], "s")


if __name__ == "__main__":
    main()
