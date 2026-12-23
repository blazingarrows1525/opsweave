"""Milestone 7 evaluation: M6A Conformal, M6B MicroRCA PPR, M6C PSI Drift & Error Audit."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp

from opsweave.evaluation.conformal import evaluate_conformal_ablation
from opsweave.evaluation.metrics import aggregate_ranking_metrics, ranking_metrics_for_case
from opsweave.fusion.multimodal_runner import _feature_groups
from opsweave.fusion.neural_ranker import _modality_split_cols
from opsweave.graph.ppr_baseline import score_case_ppr


def _compute_psi(ref: np.ndarray, cur: np.ndarray, n_bins: int = 10) -> float:
    ref_c = ref[np.isfinite(ref)]
    cur_c = cur[np.isfinite(cur)]
    if len(ref_c) < 10 or len(cur_c) < 10:
        return 0.0
    qs = np.unique(np.quantile(ref_c, np.linspace(0.0, 1.0, n_bins + 1)))
    if len(qs) < 3:
        return 0.0
    qs[0] = -np.inf
    qs[-1] = np.inf
    ref_h, _ = np.histogram(ref_c, bins=qs)
    cur_h, _ = np.histogram(cur_c, bins=qs)
    eps = 1e-4
    ref_p = np.clip(ref_h / max(1, ref_h.sum()), eps, None)
    cur_p = np.clip(cur_h / max(1, cur_h.sum()), eps, None)
    ref_p = ref_p / ref_p.sum()
    cur_p = cur_p / cur_p.sum()
    return float(np.sum((cur_p - ref_p) * np.log(cur_p / ref_p)))


def _eval_ppr_suite(feat_path: Path, edge_path: Path) -> dict[str, Any]:
    df = pd.read_parquet(feat_path)
    edges = pd.read_parquet(edge_path) if edge_path.exists() else pd.DataFrame()
    variants: dict[str, list[dict[str, float]]] = {
        "M1c_cusum_only": [],
        "unsupervised_multimodal_seed": [],
        "ppr_forward_mm": [],
        "ppr_reverse_mm": [],
        "ppr_undirected_mm": [],
    }
    for inc_id, g in df.groupby("incident_id", sort=True):
        pos = g[g["_label"] == 1]
        if pos.empty:
            continue
        gt = str(pos["candidate_service_id"].iloc[0])
        g_r = g.reset_index(drop=True)
        e_g = edges[edges["incident_id"] == str(inc_id)] if not edges.empty else pd.DataFrame()

        c_map = {
            str(s): float(v)
            for s, v in zip(g_r["candidate_service_id"], g_r["cusum_max"], strict=True)
        }
        variants["M1c_cusum_only"].append(ranking_metrics_for_case(c_map, gt))
        variants["unsupervised_multimodal_seed"].append(
            ranking_metrics_for_case(
                score_case_ppr(g_r, pd.DataFrame(), alpha=0.0, use_multimodal_seed=True), gt
            )
        )
        for direc, key in (
            ("forward", "ppr_forward_mm"),
            ("reverse", "ppr_reverse_mm"),
            ("undirected", "ppr_undirected_mm"),
        ):
            sc = score_case_ppr(g_r, e_g, direction=direc, alpha=0.70, use_multimodal_seed=True)
            variants[key].append(ranking_metrics_for_case(sc, gt))

    return {
        k: aggregate_ranking_metrics(rows, bootstrap_samples=1000, seed=42)
        for k, rows in variants.items()
    }


def main() -> None:
    t0 = time.perf_counter()

    # 1. M6A Split/Cross-Conformal Prediction Sets on leak-free M5C/M5B/E6 OOF+Transfer predictions
    oof = pd.read_parquet("artifacts/m5_prod_v1/oof_predictions.parquet")
    re2_oof = oof[oof["_suite"].str.startswith("RE2-")].copy()
    re3_oof = oof[oof["_suite"].str.startswith("RE3-")].copy()
    conformal_res = evaluate_conformal_ablation(re2_oof, re3_oof)

    # 2. M6B MicroRCA-style Personalized PageRank across all 4 graph-enabled suites (240 cases)
    ppr_suites = {
        "RE2-OB": (
            Path("experiments/fusion/re2ob_full_v1/multimodal_features.parquet"),
            Path("experiments/fusion/re2ob_full_v1/observed_edges.parquet"),
        ),
        "RE2-TT": (
            Path("experiments/fusion/re2tt_full_v1/multimodal_features.parquet"),
            Path("experiments/fusion/re2tt_full_v1/observed_edges.parquet"),
        ),
        "RE3-OB": (
            Path("experiments/fusion/re3ob_v1/multimodal_features.parquet"),
            Path("experiments/fusion/re3ob_v1/observed_edges.parquet"),
        ),
        "RE3-TT": (
            Path("experiments/fusion/re3tt_v1/multimodal_features.parquet"),
            Path("experiments/fusion/re3tt_v1/observed_edges.parquet"),
        ),
    }
    ppr_res = {name: _eval_ppr_suite(fp, ep) for name, (fp, ep) in ppr_suites.items()}

    # 3. M6C RE2 -> RE3 PSI & KS-2samp Feature Drift Audit across 69 shared E6 features
    re2_all = pd.concat(
        [
            pd.read_parquet("experiments/fusion/re2ob_full_v1/multimodal_features.parquet").assign(
                _suite="RE2-OB"
            ),
            pd.read_parquet("experiments/fusion/re2ss_full_v1/multimodal_features.parquet").assign(
                _suite="RE2-SS"
            ),
            pd.read_parquet("experiments/fusion/re2tt_full_v1/multimodal_features.parquet").assign(
                _suite="RE2-TT"
            ),
        ],
        ignore_index=True,
    )
    re3_all = pd.concat(
        [
            pd.read_parquet("experiments/fusion/re3ob_v1/multimodal_features.parquet").assign(
                _suite="RE3-OB"
            ),
            pd.read_parquet("experiments/fusion/re3ss_v1/multimodal_features.parquet").assign(
                _suite="RE3-SS"
            ),
            pd.read_parquet("experiments/fusion/re3tt_v1/multimodal_features.parquet").assign(
                _suite="RE3-TT"
            ),
        ],
        ignore_index=True,
    )
    common = (set(re2_all.columns) & set(re3_all.columns)) - {"_suite"}
    shared_e6 = sorted(_feature_groups(sorted(common))["E6_all_plus_topology"])
    mod_map = _modality_split_cols(shared_e6)
    feat_to_mod = {f: m for m, fs in mod_map.items() for f in fs}

    drift_rows: list[dict[str, Any]] = []
    for col in shared_e6:
        r_arr = re2_all[col].fillna(0.0).to_numpy(dtype="float64")
        c_arr = re3_all[col].fillna(0.0).to_numpy(dtype="float64")
        psi = _compute_psi(r_arr, c_arr)
        ks = ks_2samp(r_arr, c_arr)
        severity = "high" if psi >= 0.25 else ("moderate" if psi >= 0.10 else "low")
        drift_rows.append(
            {
                "feature": col,
                "modality": feat_to_mod.get(col, "metrics"),
                "psi": round(psi, 4),
                "ks_stat": round(float(ks.statistic), 4),
                "severity": severity,
                "re2_mean": round(float(np.mean(r_arr)), 4),
                "re3_mean": round(float(np.mean(c_arr)), 4),
            }
        )
    drift_rows.sort(key=lambda x: -float(x["psi"]))

    mod_drift: dict[str, dict[str, Any]] = {}
    for mod in ("metrics", "logs", "traces", "topo"):
        sub = [d for d in drift_rows if d["modality"] == mod]
        mod_drift[mod] = {
            "feature_count": len(sub),
            "mean_psi": round(float(np.mean([d["psi"] for d in sub])), 4) if sub else 0.0,
            "max_psi": round(float(max(d["psi"] for d in sub)), 4) if sub else 0.0,
            "high_drift_features": sum(1 for d in sub if d["severity"] == "high"),
        }

    # 4. Hard-Failure Error Audit on served M5C_tri_blend (360 cases)
    meta_all = pd.concat(
        [
            re2_all[["incident_id", "candidate_service_id", "_fault", "has_logs", "has_traces"]],
            re3_all[["incident_id", "candidate_service_id", "_fault", "has_logs", "has_traces"]],
        ],
        ignore_index=True,
    )
    oof_m = oof.merge(meta_all, on=["incident_id", "candidate_service_id"], how="left")
    acc1_misses: list[dict[str, Any]] = []
    acc3_misses: list[dict[str, Any]] = []
    miss_by_suite: dict[str, int] = {}
    miss_by_fault: dict[str, int] = {}
    for inc_id, g in oof_m.groupby("incident_id", sort=True):
        gs = g.sort_values("prob_calibrated", ascending=False).reset_index(drop=True)
        pos = gs[gs["_label"] == 1]
        if pos.empty:
            continue
        gt_rank = int(pos.index[0]) + 1
        if gt_rank > 1:
            suite = str(gs["_suite"].iloc[0])
            flt = str(pos["_fault"].iloc[0])
            miss_by_suite[suite] = miss_by_suite.get(suite, 0) + 1
            miss_by_fault[flt] = miss_by_fault.get(flt, 0) + 1
            rec = {
                "incident_id": str(inc_id),
                "suite": suite,
                "fault": flt,
                "gt_service": str(pos["candidate_service_id"].iloc[0]),
                "pred_top1": str(gs["candidate_service_id"].iloc[0]),
                "gt_rank": gt_rank,
                "top1_prob": round(float(gs["prob_calibrated"].iloc[0]), 4),
                "gt_prob": round(float(pos["prob_calibrated"].iloc[0]), 4),
                "has_logs": bool(float(gs["has_logs"].max()) > 0),
                "has_traces": bool(float(gs["has_traces"].max()) > 0),
            }
            acc1_misses.append(rec)
            if gt_rank > 3:
                acc3_misses.append(rec)

    report: dict[str, Any] = {
        "experiment_id": "exp_m6_conformal_ppr_drift_audit_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": int(oof["incident_id"].nunique()),
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        "M6A_conformal_prediction": conformal_res,
        "M6B_microrca_ppr_baselines": ppr_res,
        "M6C_re2_to_re3_feature_drift": {
            "reference_dataset": "RE2-OB+SS+TT (270 cases)",
            "current_dataset": "RE3-OB+SS+TT (90 cases)",
            "total_shared_features": len(shared_e6),
            "modality_summary": mod_drift,
            "top_15_drifted_features": drift_rows[:15],
            "all_features": drift_rows,
        },
        "error_audit_m5c_tri_blend": {
            "total_cases": int(oof["incident_id"].nunique()),
            "acc1_miss_count": len(acc1_misses),
            "acc3_miss_count": len(acc3_misses),
            "misses_by_suite": dict(sorted(miss_by_suite.items())),
            "misses_by_fault": dict(sorted(miss_by_fault.items())),
            "acc3_hard_misses": acc3_misses,
        },
    }
    out_p = Path("experiments/evaluation/m6_conformal_ppr_drift_v1/results.json")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    print("=== M6A Conformal (M5B_listwise_mlp, target=0.90 & 0.95) ===")
    for tk in ("target_0.90", "target_0.95"):
        blk = conformal_res["p_m5b_listwise"][tk]
        r2 = blk["re2_in_domain_lac"]
        r3 = blk["re3_ood_shift_lac"]
        print(
            f"  {tk} (q_lac={blk['lac_q_hat_re2']}): RE2={r2['empirical_coverage']}"
            f" (sz={r2['mean_set_size']}, sing={r2['singleton_rate']})"
            f" | RE3_OOD={r3['empirical_coverage']} (sz={r3['mean_set_size']})"
        )
    print("=== M6B MicroRCA PPR ===")
    for s, b in ppr_res.items():
        print(
            f"  {s}: CUSUM={b['M1c_cusum_only']['acc_at_1']:.4f}"
            f" | MM={b['unsupervised_multimodal_seed']['acc_at_1']:.4f}"
            f" | Fwd={b['ppr_forward_mm']['acc_at_1']:.4f}"
            f" | Rev={b['ppr_reverse_mm']['acc_at_1']:.4f}"
            f" | Undir={b['ppr_undirected_mm']['acc_at_1']:.4f}"
        )
    print("=== M6C Drift by Modality ===")
    print(" ", mod_drift)
    print("  Top 5 drifted:", [(d["feature"], d["modality"], d["psi"]) for d in drift_rows[:5]])
    print(
        f"=== Error Audit === Acc@1={len(acc1_misses)} Acc@3={len(acc3_misses)}"
        f" | suite={miss_by_suite} | fault={miss_by_fault}"
    )
    print(f"Saved {out_p} in {report['runtime_seconds']}s")


if __name__ == "__main__":
    main()
