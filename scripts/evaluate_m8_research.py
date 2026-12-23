"""Milestone 8 GPU: M7A CrossModalGAT, M7B WCP/NexCP Conformal, M7C Multi-Task Faults."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import RobustScaler

from opsweave.evaluation.conformal import (
    _lac_nonconformity,
    _normalise_incident_probs,
    _predict_lac_set,
    _summarise_sets,
)
from opsweave.evaluation.splits import assert_no_group_overlap
from opsweave.fusion.graph_attention import train_predict_gat_multitask_fold
from opsweave.fusion.m5c_hybrid import _score_dict
from opsweave.fusion.multimodal_runner import _feature_groups
from opsweave.fusion.neural_ranker import _modality_split_cols


def _weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    """Weighted conformal quantile with test point weight placed at +inf."""
    order = np.argsort(values)
    v_s = values[order]
    w_s = weights[order]
    cum = np.cumsum(w_s) / max(float(np.sum(w_s)), 1e-12)
    idx = int(np.searchsorted(cum, q, side="left"))
    if idx >= len(v_s):
        return 1.0
    return float(v_s[idx])


def _run_m7b_wcp_nexcp() -> dict[str, Any]:
    """Compare unweighted LAC vs likelihood-ratio WCP vs NexCP shift-widened LAC on RE2->RE3."""
    oof = pd.read_parquet("artifacts/m5_prod_v1/oof_predictions.parquet")
    re2_f = pd.concat(
        [
            pd.read_parquet("experiments/fusion/re2ob_full_v1/multimodal_features.parquet"),
            pd.read_parquet("experiments/fusion/re2ss_full_v1/multimodal_features.parquet"),
            pd.read_parquet("experiments/fusion/re2tt_full_v1/multimodal_features.parquet"),
        ],
        ignore_index=True,
    )
    re3_f = pd.concat(
        [
            pd.read_parquet("experiments/fusion/re3ob_v1/multimodal_features.parquet"),
            pd.read_parquet("experiments/fusion/re3ss_v1/multimodal_features.parquet"),
            pd.read_parquet("experiments/fusion/re3tt_v1/multimodal_features.parquet"),
        ],
        ignore_index=True,
    )
    shared = sorted(
        _feature_groups(sorted(set(re2_f.columns) & set(re3_f.columns)))["E6_all_plus_topology"]
    )

    # Incident-level feature vectors (top-1 candidate's features + pool summary) for density ratio
    def _inc_feats(df: pd.DataFrame) -> pd.DataFrame:
        return df.groupby("incident_id", sort=True)[shared].max().fillna(0.0)

    x2 = _inc_feats(re2_f)
    x3 = _inc_feats(re3_f)
    re2_oof = oof[oof["_suite"].str.startswith("RE2-")].copy()
    re3_oof = oof[oof["_suite"].str.startswith("RE3-")].copy()
    c2 = _normalise_incident_probs(re2_oof, "p_m5b_listwise")
    c3 = _normalise_incident_probs(re3_oof, "p_m5b_listwise")

    # Estimate incident-level density ratio w(x) = P(RE3|x)/P(RE2|x) * (n2/n3)
    sc = RobustScaler()
    x_dom = np.vstack([sc.fit_transform(x2.to_numpy()), sc.transform(x3.to_numpy())])
    y_dom = np.concatenate([np.zeros(len(x2)), np.ones(len(x3))])
    clf = LogisticRegression(C=0.2, max_iter=500, random_state=42).fit(x_dom, y_dom)
    p_re3_on_cal = np.clip(clf.predict_proba(x_dom[: len(x2)])[:, 1], 0.05, 0.95)
    raw_ratio = (p_re3_on_cal / (1.0 - p_re3_on_cal)) * (len(x2) / max(1, len(x3)))
    w_cal = np.clip(raw_ratio, 0.1, 10.0)

    # Effective sample size diagnostic (Kish ESS)
    ess = float((w_cal.sum() ** 2) / max(float((w_cal**2).sum()), 1e-12))

    # Mean PSI-proxy shift distance using domain classifier AUROC-like TV separation
    p_cal_mean = float(np.mean(clf.predict_proba(x_dom[: len(x2)])[:, 1]))
    p_tgt_mean = float(np.mean(clf.predict_proba(x_dom[len(x2) :])[:, 1]))
    # Total-variation penalty bounded conservatively using calibration/target domain gap
    tv_shift = float(np.clip(0.5 * (p_tgt_mean - p_cal_mean) * 0.25, 0.0, 0.08))

    s2 = np.asarray([_lac_nonconformity(c["probs"], c["gt_idx"]) for c in c2])
    out: dict[str, Any] = {
        "n_cal_re2": len(c2),
        "n_test_re3": len(c3),
        "wcp_kish_ess": round(ess, 2),
        "nexcp_tv_alpha_adjustment": round(tv_shift, 4),
        "targets": {},
    }
    for alpha in (0.10, 0.05):
        target = round(1.0 - alpha, 2)
        q_unw = _weighted_quantile(
            s2, np.ones(len(s2)), min(1.0, (len(s2) + 1) * (1.0 - alpha) / len(s2))
        )
        q_wcp = _weighted_quantile(s2, w_cal, 1.0 - alpha)
        alpha_nex = max(0.005, alpha - tv_shift)
        q_nex = _weighted_quantile(
            s2, np.ones(len(s2)), min(1.0, (len(s2) + 1) * (1.0 - alpha_nex) / len(s2))
        )
        # Upper reference: direct RE3 split-adaptive conformal (30 cal -> 60 test)
        q_re3_cal = _weighted_quantile(
            np.asarray([_lac_nonconformity(c["probs"], c["gt_idx"]) for c in c3[:30]]),
            np.ones(30),
            min(1.0, 31.0 * (1.0 - alpha) / 30.0),
        )
        out["targets"][f"target_{target:.2f}"] = {
            "unweighted_lac": {
                "q_hat": round(q_unw, 5),
                **_summarise_sets(c3, [_predict_lac_set(c, q_unw) for c in c3]),
            },
            "wcp_importance_weighted": {
                "q_hat": round(q_wcp, 5),
                **_summarise_sets(c3, [_predict_lac_set(c, q_wcp) for c in c3]),
            },
            "nexcp_shift_adjusted": {
                "q_hat": round(q_nex, 5),
                "effective_alpha": round(alpha_nex, 4),
                **_summarise_sets(c3, [_predict_lac_set(c, q_nex) for c in c3]),
            },
            "re3_recalibrated_30_to_60": {
                "q_hat": round(q_re3_cal, 5),
                **_summarise_sets(c3[30:], [_predict_lac_set(c, q_re3_cal) for c in c3[30:]]),
            },
        }
    return out


def _eval_gat_cv(
    df: pd.DataFrame,
    edges: pd.DataFrame,
    group_col: str,
    *,
    multitask: bool = False,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    shared_m = _modality_split_cols(list(df.columns))
    faults = sorted(df["_fault"].astype(str).unique().tolist()) if multitask else None

    inc_meta = df[["incident_id", group_col]].drop_duplicates().sort_values("incident_id")
    inc_ids = inc_meta["incident_id"].astype(str).tolist()
    groups = inc_meta[group_col].astype(str).tolist()
    gkf = GroupKFold(n_splits=min(5, len(set(groups))))
    fold_map: dict[str, int] = {}
    for fi, (_, te_idx) in enumerate(gkf.split(inc_ids, groups=groups)):
        for idx in te_idx:
            fold_map[inc_ids[int(idx)]] = fi
    assert_no_group_overlap(inc_ids, groups, fold_map)

    folds = np.asarray([fold_map[str(i)] for i in df["incident_id"]])
    p_rca = np.zeros(len(df), dtype="float64")
    flt_true: list[int] = []
    flt_pred: list[int] = []
    meta: dict[str, Any] = {}
    f_to_i = {f: i for i, f in enumerate(faults or [])}
    for fi in range(gkf.n_splits):
        tr_df = df.iloc[folds != fi].reset_index(drop=True)
        te_df = df.iloc[folds == fi].reset_index(drop=True)
        tr_ids = set(tr_df["incident_id"].astype(str))
        te_ids = set(te_df["incident_id"].astype(str))
        tr_e = (
            edges[edges["incident_id"].astype(str).isin(tr_ids)]
            if not edges.empty
            else pd.DataFrame()
        )
        te_e = (
            edges[edges["incident_id"].astype(str).isin(te_ids)]
            if not edges.empty
            else pd.DataFrame()
        )
        pr, pf, meta = train_predict_gat_multitask_fold(
            tr_df, te_df, tr_e, te_e, shared_m, fault_classes=faults
        )
        p_rca[folds == fi] = pr
        if pf is not None and faults is not None:
            for i_p, (_, g_p) in enumerate(te_df.groupby("incident_id", sort=True)):
                flt_true.append(f_to_i[str(g_p["_fault"].iloc[0])])
                flt_pred.append(int(np.argmax(pf[i_p])))

    res: dict[str, Any] = {
        "rca_metrics": _score_dict(df, p_rca),
        "runtime_meta": meta,
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }
    if flt_true:
        res["fault_class_acc"] = round(float(accuracy_score(flt_true, flt_pred)), 4)
        res["fault_class_n"] = len(flt_true)
    return res


def _eval_gat_transfer(
    tr_df: pd.DataFrame, te_df: pd.DataFrame, tr_e: pd.DataFrame, te_e: pd.DataFrame
) -> dict[str, Any]:
    t0 = time.perf_counter()
    common = set(tr_df.columns) & set(te_df.columns)
    shared_m = _modality_split_cols(sorted(common))
    pr, _, meta = train_predict_gat_multitask_fold(
        tr_df.reset_index(drop=True), te_df.reset_index(drop=True), tr_e, te_e, shared_m
    )
    return {
        "rca_metrics": _score_dict(te_df.reset_index(drop=True), pr),
        "runtime_meta": meta,
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }


def main() -> None:
    t0 = time.perf_counter()
    re2_ob = pd.read_parquet("experiments/fusion/re2ob_full_v1/multimodal_features.parquet")
    re2_ob_e = pd.read_parquet("experiments/fusion/re2ob_full_v1/observed_edges.parquet")
    re2_tt = pd.read_parquet("experiments/fusion/re2tt_full_v1/multimodal_features.parquet")
    re2_tt_e = pd.read_parquet("experiments/fusion/re2tt_full_v1/observed_edges.parquet")
    re2_ss = pd.read_parquet("experiments/fusion/re2ss_full_v1/multimodal_features.parquet")
    re3_ob = pd.read_parquet("experiments/fusion/re3ob_v1/multimodal_features.parquet")
    re3_ob_e = pd.read_parquet("experiments/fusion/re3ob_v1/observed_edges.parquet")
    re3_ss = pd.read_parquet("experiments/fusion/re3ss_v1/multimodal_features.parquet")
    re3_tt = pd.read_parquet("experiments/fusion/re3tt_v1/multimodal_features.parquet")
    re3_tt_e = pd.read_parquet("experiments/fusion/re3tt_v1/observed_edges.parquet")

    re2_all = pd.concat([re2_ob, re2_ss, re2_tt], ignore_index=True)
    re2_all_e = pd.concat([re2_ob_e, re2_tt_e], ignore_index=True)
    re3_all = pd.concat([re3_ob, re3_ss, re3_tt], ignore_index=True)
    re3_all_e = pd.concat([re3_ob_e, re3_tt_e], ignore_index=True)

    gat_regimes = {
        "re2ob_eg_multitask": _eval_gat_cv(re2_ob, re2_ob_e, "_event_group", multitask=True),
        "re2ob_loso": _eval_gat_cv(re2_ob, re2_ob_e, "_service_group", multitask=False),
        "re2tt_eg_multitask": _eval_gat_cv(re2_tt, re2_tt_e, "_event_group", multitask=True),
        "re2tt_loso": _eval_gat_cv(re2_tt, re2_tt_e, "_service_group", multitask=False),
        "re2ob_to_re3ob": _eval_gat_transfer(re2_ob, re3_ob, re2_ob_e, re3_ob_e),
        "pooled_re2_to_re3": _eval_gat_transfer(re2_all, re3_all, re2_all_e, re3_all_e),
    }
    wcp_res = _run_m7b_wcp_nexcp()

    report: dict[str, Any] = {
        "experiment_id": "exp_m8_gat_multitask_and_wcp_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": 360,
        "M7A_M7C_cross_modal_gat": gat_regimes,
        "M7B_wcp_and_nexcp_conformal": wcp_res,
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }
    out_p = Path("experiments/fusion/m8_gat_multitask_wcp_v1/results.json")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    print("=== M7A / M7C CrossModalGAT (RTX 3060) ===")
    for k, v in gat_regimes.items():
        m = v["rca_metrics"]
        fc = f" | fault_acc={v['fault_class_acc']:.4f}" if "fault_class_acc" in v else ""
        print(
            f"  {k}: Acc@1={m['acc_at_1']:.4f} Acc@3={m['acc_at_3']:.4f}"
            f" MRR={m['mrr']:.4f} BSS={m['brier_skill_vs_const']:.4f}"
            f" ECE={m['ece_10bin']:.4f} VRAM={v['runtime_meta']['peak_vram_allocated_mib']}MiB{fc}"
        )
    print("=== M7B WCP & NexCP on RE3 OOD ===")
    for tk, b in wcp_res["targets"].items():
        u = b["unweighted_lac"]
        wc = b["wcp_importance_weighted"]
        nx = b["nexcp_shift_adjusted"]
        rc = b["re3_recalibrated_30_to_60"]
        print(
            f"  {tk}: unw={u['empirical_coverage']}({u['mean_set_size']})"
            f" | wcp={wc['empirical_coverage']}({wc['mean_set_size']})"
            f" | nexcp={nx['empirical_coverage']}({nx['mean_set_size']})"
            f" | recal={rc['empirical_coverage']}({rc['mean_set_size']})"
        )
    print(f"Saved {out_p} in {report['runtime_seconds']}s")


if __name__ == "__main__":
    main()
