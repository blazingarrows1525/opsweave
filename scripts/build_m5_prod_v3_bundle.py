"""Milestone 20: Build & validate artifacts/m5_prod_v3/ (M5E_knn_gated_oof_v3_jsd_min10).

Preserves artifacts/m5_prod_v1/ and artifacts/m5_prod_v2/ untouched.
Evaluates:
1. 5-fold event-grouped RE2 OOF (270 faulty + 270 matched healthy placebo).
2. Pooled RE2 -> zero-shot RE3 transfer (90 faulty + 90 matched healthy placebo).
3. Strict Leave-One-Fault-Out (LOFO, 270 RE2 cases) verifying zero regression vs p_tri_v2.
4. Dual-gate Rule A (min_top=0.5909, quiet_thr=0.746517) placebo calibration.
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
from sklearn.metrics import brier_score_loss, roc_auc_score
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
from opsweave.fusion.m5c_hybrid import _train_predict_listwise_fold
from opsweave.fusion.multimodal_runner import _feature_groups
from opsweave.fusion.neural_ranker import _modality_split_cols
from opsweave.fusion.shift_gate import SchemaKnnShiftGate
from opsweave.verification.verifier import (
    HEALTHY_EXCEEDANCE_THRESHOLD,
    QUIET_CALIBRATED_MIN_TOP_SCORE,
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


def _score(df: pd.DataFrame, col: str) -> dict[str, Any]:
    rows: list[dict[str, float]] = []
    for _, g in df.groupby("incident_id", sort=True):
        pos = g[g["_label"] == 1]
        if pos.empty:
            continue
        gt = str(pos["candidate_service_id"].iloc[0])
        sc = {str(s): float(v) for s, v in zip(g["candidate_service_id"], g[col], strict=True)}
        rows.append(ranking_metrics_for_case(sc, gt))
    agg: dict[str, Any] = dict(aggregate_ranking_metrics(rows, bootstrap_samples=1000, seed=42))
    y = df["_label"].to_numpy(dtype="float64")
    p = np.clip(df[col].to_numpy(dtype="float64"), 0.0, 1.0)
    br = float(np.mean(y))
    bc = br * (1.0 - br)
    brier = float(brier_score_loss(y, p))
    agg["brier_score"] = round(brier, 6)
    agg["brier_skill_vs_const"] = round(1.0 - brier / bc, 4) if bc > 0 else 0.0
    agg["ece_10bin"] = expected_calibration_error(y, p, n_bins=10)
    return agg


def _quiet_thr(pl: pd.DataFrame, col: str, alpha: float = 0.05) -> float:
    tops = [
        float(g[col].max())
        for _, g in pl.groupby("incident_id", sort=True)
        if float(g["faulty_tp_rate"].max()) < HEALTHY_EXCEEDANCE_THRESHOLD
    ]
    return round(float(np.quantile(np.asarray(tops, dtype="float64"), 1.0 - alpha)), 6)


def _eval_rule_a(df: pd.DataFrame, col: str, min_top: float, *, is_placebo: bool) -> dict[str, Any]:
    n = ans = ok = 0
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
            quiet_calibrated_min_top_score=QUIET_CALIBRATED_MIN_TOP_SCORE,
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


def main() -> None:
    t0 = time.perf_counter()
    cfg = EvaluationConfig(
        experiment_id="exp_m5_prod_oof_serving_bundle_v3",
        data_config=Path("configs/data/rcaeval_re2ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob"),
        output_dir=Path("experiments/fusion/m5_prod_oof_v3"),
        artifacts_dir=Path("artifacts/m5_prod_v3"),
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
    re2_all = pd.concat(re2_dfs, ignore_index=True)
    re3_all = pd.concat(re3_dfs, ignore_index=True)
    pl_all = _mask_jsd(pd.read_parquet(PLACEBO_PATH), 10)
    pl_all["_label"] = 0
    pl_all["_suite"] = pl_all["dataset"].astype(str)
    pl_re2 = pl_all[pl_all["_suite"].str.startswith("RE2")].reset_index(drop=True)
    pl_re3 = pl_all[pl_all["_suite"].str.startswith("RE3")].reset_index(drop=True)

    common = (set(re2_all.columns) & set(re3_all.columns)) - {"_suite", "_oof_group"}
    for f in [*re2_dfs, *re3_dfs]:
        common &= set(f.columns)
    shared_e6 = sorted(_feature_groups(sorted(common))["E6_all_plus_topology"])
    shared_m = _modality_split_cols(sorted(common))
    for c in shared_e6:
        if c not in pl_re2.columns:
            pl_re2[c] = 0.0
        if c not in pl_re3.columns:
            pl_re3[c] = 0.0

    # 1. RE2 5-fold event-grouped OOF (faulty + matched healthy placebo)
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
    combo_cols = sorted(set(shared_e6) | {"incident_id", "candidate_service_id", "_label"})
    keep = [
        "incident_id",
        "candidate_service_id",
        "_label",
        "_suite",
        "faulty_tp_rate",
        "has_logs",
        "has_traces",
    ]
    r2_p = {k: np.zeros(len(re2_all), dtype="float64") for k in ("lgb", "plr", "lst", "knn")}
    r2_sh = np.zeros(len(re2_all), dtype="bool")
    p2_p = {k: np.zeros(len(pl_re2), dtype="float64") for k in ("lgb", "plr", "lst")}
    p2_sh = np.zeros(len(pl_re2), dtype="bool")

    for fi in range(cfg.cv_folds):
        tr = re2_all.iloc[folds != fi].reset_index(drop=True)
        te = re2_all.iloc[folds == fi].reset_index(drop=True)
        tp = pl_re2.iloc[pl2_folds == fi].reset_index(drop=True)
        nf = len(te)
        te_c = pd.concat([te[combo_cols], tp[combo_cols]], ignore_index=True)

        x_tr = tr[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        y_tr = tr["_label"].to_numpy(dtype="int64")
        g_tr = tr["_oof_group"].to_numpy()
        lgb = _make_lgbm_clf(cfg).fit(x_tr, y_tr)
        plr = _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg)
        x_te = te[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        x_tp = tp[shared_e6].fillna(0.0).to_numpy(dtype="float64")

        r2_p["lgb"][folds == fi] = np.asarray(lgb.predict_proba(x_te), dtype="float64")[:, 1]
        p2_p["lgb"][pl2_folds == fi] = np.asarray(lgb.predict_proba(x_tp), dtype="float64")[:, 1]
        r2_p["plr"][folds == fi] = np.asarray(plr.predict_proba(x_te), dtype="float64")[:, 1]
        p2_p["plr"][pl2_folds == fi] = np.asarray(plr.predict_proba(x_tp), dtype="float64")[:, 1]

        lst_c, _ = _train_predict_listwise_fold(tr, te_c, shared_m)
        r2_p["lst"][folds == fi] = lst_c[:nf]
        p2_p["lst"][pl2_folds == fi] = lst_c[nf:]

        gate = SchemaKnnShiftGate.fit(tr, k=5, quantile=0.95)
        km = gate.score_incidents(te_c)
        r2_p["knn"][folds == fi] = np.asarray([km[str(i)][0] for i in te["incident_id"]])
        r2_sh[folds == fi] = np.asarray([km[str(i)][1] for i in te["incident_id"]], dtype="bool")
        p2_sh[pl2_folds == fi] = np.asarray(
            [km[str(i)][1] for i in tp["incident_id"]], dtype="bool"
        )
        print(f"  RE2 OOF fold {fi + 1}/{cfg.cv_folds} done (q95={gate.threshold_q95:.4f})")

    # 2. Pooled RE2 -> zero-shot RE3 (faulty + placebo) & full ShiftGate artifact
    x_re2 = re2_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    y_re2 = re2_all["_label"].to_numpy(dtype="int64")
    g_re2 = re2_all["_oof_group"].to_numpy()
    lgb_full = _make_lgbm_clf(cfg).fit(x_re2, y_re2)
    plr_full = _fit_calibrated_lr(x_re2, y_re2, g_re2, cfg)
    gate_full = SchemaKnnShiftGate.fit(re2_all, k=5, quantile=0.95)

    re3_c = pd.concat([re3_all[combo_cols], pl_re3[combo_cols]], ignore_index=True)
    n3 = len(re3_all)
    lst3_c, _ = _train_predict_listwise_fold(re2_all.reset_index(drop=True), re3_c, shared_m)
    km3 = gate_full.score_incidents(re3_c)

    re2_oof = re2_all[keep].copy()
    re2_oof["p_lgbm"] = r2_p["lgb"]
    re2_oof["p_platt_lr"] = r2_p["plr"]
    re2_oof["p_listwise"] = r2_p["lst"]
    re2_oof["knn_shift"] = r2_p["knn"]
    re2_oof["is_shifted_q95"] = r2_sh
    re2_oof["p_tri_v2"] = (re2_oof["p_lgbm"] + re2_oof["p_platt_lr"] + re2_oof["p_listwise"]) / 3.0
    re2_oof["prob_calibrated"] = gate_full.blend_probabilities(
        p_lgbm=r2_p["lgb"], p_platt_lr=r2_p["plr"], p_listwise=r2_p["lst"], is_shifted=r2_sh
    )
    re2_oof["score_source"] = "oof_re2_event_grouped_5fold"

    re3_oof = re3_all[keep].copy()
    x3 = re3_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    r3_lgb = np.asarray(lgb_full.predict_proba(x3), dtype="float64")[:, 1]
    r3_plr = np.asarray(plr_full.predict_proba(x3), dtype="float64")[:, 1]
    r3_lst = lst3_c[:n3]
    r3_sh = np.asarray([km3[str(i)][1] for i in re3_all["incident_id"]], dtype="bool")
    re3_oof["p_lgbm"] = r3_lgb
    re3_oof["p_platt_lr"] = r3_plr
    re3_oof["p_listwise"] = r3_lst
    re3_oof["knn_shift"] = np.asarray([km3[str(i)][0] for i in re3_all["incident_id"]])
    re3_oof["is_shifted_q95"] = r3_sh
    re3_oof["p_tri_v2"] = (r3_lgb + r3_plr + r3_lst) / 3.0
    re3_oof["prob_calibrated"] = gate_full.blend_probabilities(
        p_lgbm=r3_lgb, p_platt_lr=r3_plr, p_listwise=r3_lst, is_shifted=r3_sh
    )
    re3_oof["score_source"] = "zero_shot_re2_to_re3"

    all_oof = pd.concat([re2_oof, re3_oof], ignore_index=True)

    pl2_out = pl_re2[keep].copy()
    pl2_out["p_tri_v2"] = (p2_p["lgb"] + p2_p["plr"] + p2_p["lst"]) / 3.0
    pl2_out["prob_calibrated"] = gate_full.blend_probabilities(
        p_lgbm=p2_p["lgb"], p_platt_lr=p2_p["plr"], p_listwise=p2_p["lst"], is_shifted=p2_sh
    )
    pl3_out = pl_re3[keep].copy()
    xp3 = pl_re3[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    p3_lgb = np.asarray(lgb_full.predict_proba(xp3), dtype="float64")[:, 1]
    p3_plr = np.asarray(plr_full.predict_proba(xp3), dtype="float64")[:, 1]
    p3_lst = lst3_c[n3:]
    p3_sh = np.asarray([km3[str(i)][1] for i in pl_re3["incident_id"]], dtype="bool")
    pl3_out["p_tri_v2"] = (p3_lgb + p3_plr + p3_lst) / 3.0
    pl3_out["prob_calibrated"] = gate_full.blend_probabilities(
        p_lgbm=p3_lgb, p_platt_lr=p3_plr, p_listwise=p3_lst, is_shifted=p3_sh
    )

    # 3. Strict LOFO (270 RE2 cases, unseen infra fault class) check!
    fault_classes = sorted(re2_all["_fault"].astype(str).unique().tolist())
    lofo_parts: list[pd.DataFrame] = []
    for hf in fault_classes:
        tr = re2_all[re2_all["_fault"].astype(str) != hf].reset_index(drop=True)
        te = re2_all[re2_all["_fault"].astype(str) == hf].reset_index(drop=True)
        x_tr = tr[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        y_tr = tr["_label"].to_numpy(dtype="int64")
        g_tr = tr["_oof_group"].to_numpy()
        x_te = te[shared_e6].fillna(0.0).to_numpy(dtype="float64")
        pl_s = np.asarray(_make_lgbm_clf(cfg).fit(x_tr, y_tr).predict_proba(x_te), dtype="float64")[
            :, 1
        ]
        pr_s = np.asarray(
            _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg).predict_proba(x_te), dtype="float64"
        )[:, 1]
        ls_s, _ = _train_predict_listwise_fold(tr, te, shared_m)
        g_l = SchemaKnnShiftGate.fit(tr, k=5, quantile=0.95)
        km_l = g_l.score_incidents(te)
        sh_l = np.asarray([km_l[str(i)][1] for i in te["incident_id"]], dtype="bool")
        part = te[["incident_id", "candidate_service_id", "_label", "_fault"]].copy()
        part["p_tri_v2"] = (pl_s + pr_s + ls_s) / 3.0
        part["prob_calibrated"] = g_l.blend_probabilities(
            p_lgbm=pl_s, p_platt_lr=pr_s, p_listwise=ls_s, is_shifted=sh_l
        )
        part["is_shifted_q95"] = sh_l
        lofo_parts.append(part)
        print(f"  LOFO '{hf}' done (shifted={int(sh_l.sum())}/{len(sh_l)} rows)")
    lofo_all = pd.concat(lofo_parts, ignore_index=True)

    # Metrics + dual-gate Rule A
    d2 = re2_oof.groupby("incident_id")["knn_shift"].first().to_numpy()
    d3 = re3_oof.groupby("incident_id")["knn_shift"].first().to_numpy()
    shift_auroc = round(
        float(
            roc_auc_score(
                np.concatenate([np.zeros(len(d2)), np.ones(len(d3))]),
                np.concatenate([d2, d3]),
            )
        ),
        4,
    )
    thr_v3 = _quiet_thr(pl2_out, "prob_calibrated", alpha=0.05)
    thr_v2 = _quiet_thr(pl2_out, "p_tri_v2", alpha=0.05)

    # Save bundle artifacts/m5_prod_v3/ (leaving v1 and v2 untouched!)
    art = cfg.artifacts_dir
    art.mkdir(parents=True, exist_ok=True)
    oof_p = art / "oof_predictions.parquet"
    lgb_p = art / "pooled_re2_lgbm.joblib"
    plr_p = art / "pooled_re2_platt_lr.joblib"
    ref_p = art / "schema_knn_ref_z.npy"
    all_oof.to_parquet(oof_p, index=False)
    joblib.dump(lgb_full, lgb_p)
    joblib.dump(plr_full, plr_p)
    np.save(ref_p, gate_full.ref_z)

    manifest = {
        "model_version": "M5E_knn_gated_oof_v3_jsd_min10",
        "blend_policy": (
            "in_domain=tri_blend(1/3,1/3,1/3); shifted_q95=drop_lr(0.35*lgbm+0.65*listwise)"
        ),
        "log_feature_version": "logs_v1.2.0",
        "min_jsd_window_count": 10,
        "recommended_min_top_score": thr_v3,
        "quiet_calibrated_min_top_score": QUIET_CALIBRATED_MIN_TOP_SCORE,
        "schema_knn_gate": gate_full.to_dict(),
        "shared_e6_features": shared_e6,
        "artifact_sha256": {
            oof_p.name: sha256_file(oof_p),
            lgb_p.name: sha256_file(lgb_p),
            plr_p.name: sha256_file(plr_p),
            ref_p.name: sha256_file(ref_p),
        },
    }
    (art / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    report: dict[str, Any] = {
        "experiment_id": "exp_m5_prod_oof_serving_bundle_v3",
        "model_version": "M5E_knn_gated_oof_v3_jsd_min10",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": int(all_oof["incident_id"].nunique()),
        "shared_e6_feature_count": len(shared_e6),
        "shift_gate": {
            **gate_full.to_dict(),
            "oof_re2_vs_re3_auroc": shift_auroc,
            "re2_shifted_rate": round(
                float(re2_oof.groupby("incident_id")["is_shifted_q95"].first().mean()), 4
            ),
            "re3_shifted_rate": round(
                float(re3_oof.groupby("incident_id")["is_shifted_q95"].first().mean()), 4
            ),
        },
        "overall_360": {
            "p_tri_v2": _score(all_oof, "p_tri_v2"),
            "p_knn_gated_v3": _score(all_oof, "prob_calibrated"),
        },
        "re2_oof_270": {
            "p_tri_v2": _score(re2_oof, "p_tri_v2"),
            "p_knn_gated_v3": _score(re2_oof, "prob_calibrated"),
        },
        "re3_zs_90": {
            "p_tri_v2": _score(re3_oof, "p_tri_v2"),
            "p_knn_gated_v3": _score(re3_oof, "prob_calibrated"),
        },
        "lofo_re2_270": {
            "p_tri_v2": _score(lofo_all, "p_tri_v2"),
            "p_knn_gated_v3": _score(lofo_all, "prob_calibrated"),
        },
        "dual_gate_rule_A": {
            "p_tri_v2": {
                "min_top_score": thr_v2,
                "quiet_thr": QUIET_CALIBRATED_MIN_TOP_SCORE,
                "pl_re2": _eval_rule_a(pl2_out, "p_tri_v2", thr_v2, is_placebo=True),
                "pl_re3": _eval_rule_a(pl3_out, "p_tri_v2", thr_v2, is_placebo=True),
                "re2_faulty": _eval_rule_a(re2_oof, "p_tri_v2", thr_v2, is_placebo=False),
                "re3_faulty": _eval_rule_a(re3_oof, "p_tri_v2", thr_v2, is_placebo=False),
            },
            "p_knn_gated_v3": {
                "min_top_score": thr_v3,
                "quiet_thr": QUIET_CALIBRATED_MIN_TOP_SCORE,
                "pl_re2": _eval_rule_a(pl2_out, "prob_calibrated", thr_v3, is_placebo=True),
                "pl_re3": _eval_rule_a(pl3_out, "prob_calibrated", thr_v3, is_placebo=True),
                "re2_faulty": _eval_rule_a(re2_oof, "prob_calibrated", thr_v3, is_placebo=False),
                "re3_faulty": _eval_rule_a(re3_oof, "prob_calibrated", thr_v3, is_placebo=False),
            },
        },
        "artifact_sha256": manifest["artifact_sha256"],
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }
    out = Path("experiments/fusion/m5_prod_oof_v3/results.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"\nBuilt artifacts/m5_prod_v3/ in {report['runtime_seconds']}s | AUROC={shift_auroc}")
    for sec in ("overall_360", "re2_oof_270", "re3_zs_90", "lofo_re2_270"):
        v2r, v3r = report[sec]["p_tri_v2"], report[sec]["p_knn_gated_v3"]
        print(
            f"  {sec:12s}: v2 Acc@1={v2r['acc_at_1']:.4f} MRR={v2r['mrr']:.4f} "
            f"BSS={v2r['brier_skill_vs_const']:.4f} -> "
            f"v3 Acc@1={v3r['acc_at_1']:.4f} MRR={v3r['mrr']:.4f} "
            f"BSS={v3r['brier_skill_vs_const']:.4f}"
        )
    print("  Rule A v3:", report["dual_gate_rule_A"]["p_knn_gated_v3"])


if __name__ == "__main__":
    main()
