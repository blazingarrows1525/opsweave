"""Head-to-head leak-free challenger: sparse-log JSD masking (min_count=10) vs baseline (v1).

Evaluates strictly apples-to-apples across all 360 faulty + 360 placebo RE2/RE3 windows:
1. Unsupervised multimodal blend (0.50 metrics + 0.25 log JSD + 0.25 trace self-p95).
2. Supervised 5-fold event-grouped RE2 OOF + zero-shot RE2->RE3 (E6_lgbm, E6_platt_lr,
   M5B_listwise_mlp, M5C_tri_blend).
3. Healthy-window false alarms (ADR-0010 for unsupervised blend; ADR-0011 quiet-threshold
   calibrated strictly on RE2 quiet windows at alpha=0.05 and tested zero-shot on RE3 + LOSO).
4. Empirical cross-modality contradiction audit using quiet-window-calibrated thresholds.

Writes tracked JSON summaries (no weights/parquet) to:
- experiments/fusion/m5_prod_oof_v2/results.json
- experiments/evaluation/contradiction_calibration_v1/results.json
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
from opsweave.fusion.m5c_hybrid import _train_predict_listwise_fold
from opsweave.fusion.multimodal_runner import _feature_groups
from opsweave.fusion.neural_ranker import _modality_split_cols
from opsweave.verification.verifier import (
    HEALTHY_EXCEEDANCE_THRESHOLD,
    evaluate_evidence_sufficiency,
)

RE2_PATHS = (
    ("RE2-OB", Path("experiments/fusion/re2ob_full_v1/multimodal_features.parquet")),
    ("RE2-SS", Path("experiments/fusion/re2ss_full_v1/multimodal_features.parquet")),
    ("RE2-TT", Path("experiments/fusion/re2tt_full_v1/multimodal_features.parquet")),
)
RE3_PATHS = (
    ("RE3-OB", Path("experiments/fusion/re3ob_v1/multimodal_features.parquet")),
    ("RE3-SS", Path("experiments/fusion/re3ss_v1/multimodal_features.parquet")),
    ("RE3-TT", Path("experiments/fusion/re3tt_v1/multimodal_features.parquet")),
)
PLACEBO_PATH = Path(
    "experiments/evaluation/e12_offline_multimodal_no_fault_v1/placebo_features.parquet"
)


def _mask_sparse_jsd(df: pd.DataFrame, min_count: int) -> pd.DataFrame:
    out = df.copy()
    if min_count > 0 and {"log_template_jsd", "log_norm_count", "log_fault_count"} <= set(
        out.columns
    ):
        ok = (out["log_norm_count"] >= min_count) & (out["log_fault_count"] >= min_count)
        out["log_template_jsd"] = out["log_template_jsd"].where(ok, 0.0)
    return out


def _unsupervised_blend(g: pd.DataFrame) -> pd.Series:
    cmax = max(float(g["cusum_max"].max()), 1e-6)
    jmax = max(float(g["log_template_jsd"].max()), 1e-6) if "log_template_jsd" in g else 1.0
    tmax = (
        max(float(g["trace_self_p95_log_ratio"].clip(lower=0).max()), 1e-6)
        if "trace_self_p95_log_ratio" in g
        else 1.0
    )
    l_term = g["log_template_jsd"] / jmax if "log_template_jsd" in g else 0.0
    t_term = (
        g["trace_self_p95_log_ratio"].clip(lower=0) / tmax
        if "trace_self_p95_log_ratio" in g
        else 0.0
    )
    return 0.50 * (g["cusum_max"] / cmax) + 0.25 * l_term + 0.25 * t_term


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


def _mods_for_group(g: pd.DataFrame) -> list[str]:
    mods = ["metrics"]
    if "has_logs" in g.columns and float(g["has_logs"].max()) > 0:
        mods.append("logs")
    if "has_traces" in g.columns and float(g["has_traces"].max()) > 0:
        mods.append("traces")
    return mods


def _gate_stats(
    df: pd.DataFrame,
    score_col: str,
    *,
    calibrated: bool,
    apply_healthy_gate: bool,
    min_top_score_override: float | None = None,
    is_faulty: bool,
) -> dict[str, Any]:
    n = 0
    answered = 0
    correct_when_ans = 0
    for _, g in df.groupby("incident_id", sort=True):
        n += 1
        mods = _mods_for_group(g)
        exc = float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else 0.0
        svcs = g["candidate_service_id"].astype(str).tolist()
        vals = g[score_col].to_numpy(dtype="float64").tolist()
        ranked = sorted(zip(svcs, vals, strict=True), key=lambda x: (-x[1], x[0]))
        dec = evaluate_evidence_sufficiency(
            ranked_candidates=ranked,
            modalities_present=mods,
            supporting_signal_count=len(mods),
            contradiction_count=0,
            incident_exceedance=exc if apply_healthy_gate else None,
            score_is_calibrated=calibrated,
            min_top_score=(
                min_top_score_override
                if min_top_score_override is not None
                else (0.5 if calibrated else 0.55)
            ),
        )
        if dec.status == "SUPPORTED_HYPOTHESIS":
            answered += 1
            if is_faulty:
                pos = g[g["_label"] == 1]
                if not pos.empty and ranked[0][0] == str(pos["candidate_service_id"].iloc[0]):
                    correct_when_ans += 1
    out: dict[str, Any] = {
        "n": n,
        "supported": answered,
        "rate": round(answered / n, 4) if n else 0.0,
        "ci95": wilson_interval(answered, n),
    }
    if is_faulty:
        out["acc1_when_answered"] = round(correct_when_ans / answered, 4) if answered else 0.0
    return out


def _quiet_threshold(
    placebo_df: pd.DataFrame, score_col: str, alpha: float = 0.05
) -> tuple[float, int]:
    quiet_tops: list[float] = []
    for _, g in placebo_df.groupby("incident_id", sort=True):
        exc = float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else 0.0
        if exc < HEALTHY_EXCEEDANCE_THRESHOLD:
            quiet_tops.append(float(g[score_col].max()))
    if not quiet_tops:
        return 0.5, 0
    arr = np.asarray(quiet_tops, dtype="float64")
    q = float(np.quantile(arr, 1.0 - alpha))
    return round(q, 6), len(quiet_tops)


def _run_variant(
    name: str,
    min_count: int,
    re2_raw: pd.DataFrame,
    re3_raw: pd.DataFrame,
    placebo_raw: pd.DataFrame,
    shared_e6: list[str],
    shared_m: dict[str, list[str]],
    cfg: EvaluationConfig,
    save_artifacts: bool = False,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    re2_all = _mask_sparse_jsd(re2_raw, min_count)
    re3_all = _mask_sparse_jsd(re3_raw, min_count)
    pl_all = _mask_sparse_jsd(placebo_raw, min_count)

    # Unsupervised blend
    re2_b_parts = [
        g.assign(_blend=_unsupervised_blend(g))
        for _, g in re2_all.groupby("incident_id", sort=False)
    ]
    re3_b_parts = [
        g.assign(_blend=_unsupervised_blend(g))
        for _, g in re3_all.groupby("incident_id", sort=False)
    ]
    pl_b_parts = [
        g.assign(_blend=_unsupervised_blend(g))
        for _, g in pl_all.groupby("incident_id", sort=False)
    ]
    re2_b = pd.concat(re2_b_parts, ignore_index=True)
    re3_b = pd.concat(re3_b_parts, ignore_index=True)
    pl_b = pd.concat(pl_b_parts, ignore_index=True)
    all_b = pd.concat([re2_b, re3_b], ignore_index=True)

    # 5-fold event-grouped RE2 OOF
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
    re2_oof["p_m5b_listwise"] = p_lst
    re2_oof["prob_calibrated"] = (p_lgb + p_plr + p_lst) / 3.0
    re2_oof["score_source"] = "oof_re2_event_grouped_5fold"

    # Fit pooled RE2 -> score RE3 (zero-shot) AND placebo (note: RE2 placebo is in-sample for
    # pooled RE2 model, so zero-shot RE3 placebo is the strict generalization check!)
    x_re2 = re2_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    y_re2 = re2_all["_label"].to_numpy(dtype="int64")
    g_re2 = re2_all["_oof_group"].to_numpy()
    x_re3 = re3_all[shared_e6].fillna(0.0).to_numpy(dtype="float64")
    x_pl = pl_all.reindex(columns=shared_e6, fill_value=0.0).fillna(0.0).to_numpy(dtype="float64")
    lgbm_full = _make_lgbm_clf(cfg).fit(x_re2, y_re2)
    plr_full = _fit_calibrated_lr(x_re2, y_re2, g_re2, cfg)
    r3_lgb = np.asarray(lgbm_full.predict_proba(x_re3), dtype="float64")[:, 1]
    r3_plr = np.asarray(plr_full.predict_proba(x_re3), dtype="float64")[:, 1]
    r3_lst, vram_re3 = _train_predict_listwise_fold(
        re2_all.reset_index(drop=True), re3_all.reset_index(drop=True), shared_m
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
    re3_oof["p_m5b_listwise"] = r3_lst
    re3_oof["prob_calibrated"] = (r3_lgb + r3_plr + r3_lst) / 3.0
    re3_oof["score_source"] = "zero_shot_re2_to_re3"

    all_oof = pd.concat([re2_oof, re3_oof], ignore_index=True)

    pl_scored = pl_all[
        [
            "incident_id",
            "candidate_service_id",
            "dataset",
            "system_id",
            "faulty_tp_rate",
            "has_logs",
            "has_traces",
        ]
    ].copy()
    pl_scored["p_lgbm"] = np.asarray(lgbm_full.predict_proba(x_pl), dtype="float64")[:, 1]
    pl_scored["p_platt_lr"] = np.asarray(plr_full.predict_proba(x_pl), dtype="float64")[:, 1]
    pl_re2 = pl_scored[pl_scored["dataset"].str.startswith("RE2")].copy()
    pl_re3 = pl_scored[pl_scored["dataset"].str.startswith("RE3")].copy()

    # ADR-0011: fit threshold strictly on RE2 quiet windows (alpha=0.05) -> test zero-shot on RE3
    thr_lgb_re2, n_q_re2 = _quiet_threshold(pl_re2, "p_lgbm", alpha=0.05)
    thr_lgb_all, n_q_all = _quiet_threshold(pl_scored, "p_lgbm", alpha=0.05)

    # Also compute leak-free LOSO threshold on RE2+RE3
    loso_fa_sup = 0
    loso_n = 0
    loso_thrs: dict[str, float] = {}
    for sys_id in sorted(pl_scored["system_id"].unique()):
        tr_p = pl_scored[pl_scored["system_id"] != sys_id]
        te_p = pl_scored[pl_scored["system_id"] == sys_id]
        t_sys, _ = _quiet_threshold(tr_p, "p_lgbm", alpha=0.05)
        loso_thrs[str(sys_id)] = t_sys
        st = _gate_stats(
            te_p,
            "p_lgbm",
            calibrated=True,
            apply_healthy_gate=True,
            min_top_score_override=t_sys,
            is_faulty=False,
        )
        loso_fa_sup += int(st["supported"])
        loso_n += int(st["n"])

    per_suite: dict[str, dict[str, Any]] = {}
    for suite_name, g_s in all_oof.groupby("_suite", sort=True):
        per_suite[str(suite_name)] = {
            "score_source": str(g_s["score_source"].iloc[0]),
            "E6_lgbm": _score_subset(g_s, "p_lgbm"),
            "E6_platt_lr": _score_subset(g_s, "p_platt_lr"),
            "M5B_listwise_mlp": _score_subset(g_s, "p_m5b_listwise"),
            "M5C_tri_blend": _score_subset(g_s, "prob_calibrated"),
        }

    per_suite_unsup: dict[str, dict[str, Any]] = {}
    for suite_name, g_s in all_b.groupby("_suite", sort=True):
        per_suite_unsup[str(suite_name)] = _score_subset(g_s, "_blend")

    artifact_sha: dict[str, str] = {}
    if save_artifacts:
        art_dir = Path("artifacts/m5_prod_v2")
        art_dir.mkdir(parents=True, exist_ok=True)
        oof_p = art_dir / "oof_predictions.parquet"
        lgb_p = art_dir / "pooled_re2_lgbm.joblib"
        plr_p = art_dir / "pooled_re2_platt_lr.joblib"
        all_oof[
            [
                "incident_id",
                "candidate_service_id",
                "_label",
                "_suite",
                "p_lgbm",
                "p_platt_lr",
                "p_m5b_listwise",
                "prob_calibrated",
                "score_source",
            ]
        ].to_parquet(oof_p, index=False)
        joblib.dump(lgbm_full, lgb_p)
        joblib.dump(plr_full, plr_p)
        artifact_sha = {
            oof_p.name: sha256_file(oof_p),
            lgb_p.name: sha256_file(lgb_p),
            plr_p.name: sha256_file(plr_p),
        }

    result = {
        "variant": name,
        "min_jsd_window_count": min_count,
        "runtime_meta": {"oof_last_fold": vram_meta, "re3_transfer": vram_re3},
        "overall_served_metrics": {
            "unsupervised_blend": _score_subset(all_b, "_blend"),
            "E6_lgbm": _score_subset(all_oof, "p_lgbm"),
            "E6_platt_lr": _score_subset(all_oof, "p_platt_lr"),
            "M5B_listwise_mlp": _score_subset(all_oof, "p_m5b_listwise"),
            "M5C_tri_blend": _score_subset(all_oof, "prob_calibrated"),
        },
        "re2_oof_metrics": {
            "unsupervised_blend": _score_subset(re2_b, "_blend"),
            "M5C_tri_blend": _score_subset(re2_oof, "prob_calibrated"),
            "E6_lgbm": _score_subset(re2_oof, "p_lgbm"),
        },
        "re3_zero_shot_metrics": {
            "unsupervised_blend": _score_subset(re3_b, "_blend"),
            "M5C_tri_blend": _score_subset(re3_oof, "prob_calibrated"),
            "E6_lgbm": _score_subset(re3_oof, "p_lgbm"),
        },
        "healthy_window_gates": {
            "unsupervised_blend_before_gate_360": _gate_stats(
                pl_b, "_blend", calibrated=False, apply_healthy_gate=False, is_faulty=False
            ),
            "unsupervised_blend_adr0010_360": _gate_stats(
                pl_b, "_blend", calibrated=False, apply_healthy_gate=True, is_faulty=False
            ),
            "unsupervised_blend_adr0010_re3_90": _gate_stats(
                pl_b[pl_b["dataset"].str.startswith("RE3")],
                "_blend",
                calibrated=False,
                apply_healthy_gate=True,
                is_faulty=False,
            ),
            "unsupervised_blend_fault_cov_360": _gate_stats(
                all_b, "_blend", calibrated=False, apply_healthy_gate=True, is_faulty=True
            ),
            "re2_quiet_threshold_lgbm_alpha05": thr_lgb_re2,
            "re2_quiet_n": n_q_re2,
            "pooled_quiet_threshold_lgbm_alpha05": thr_lgb_all,
            "pooled_quiet_n": n_q_all,
            "e6_lgbm_adr0010_only_360": _gate_stats(
                pl_scored, "p_lgbm", calibrated=True, apply_healthy_gate=True, is_faulty=False
            ),
            "e6_lgbm_adr0011_re2_to_re3_90": _gate_stats(
                pl_re3,
                "p_lgbm",
                calibrated=True,
                apply_healthy_gate=True,
                min_top_score_override=thr_lgb_re2,
                is_faulty=False,
            ),
            "e6_lgbm_adr0011_loso_360": {
                "n": loso_n,
                "supported": loso_fa_sup,
                "rate": round(loso_fa_sup / loso_n, 4) if loso_n else 0.0,
                "ci95": wilson_interval(loso_fa_sup, loso_n),
                "by_system_threshold": loso_thrs,
            },
            "e6_lgbm_adr0011_fault_cov_360": _gate_stats(
                all_oof,
                "p_lgbm",
                calibrated=True,
                apply_healthy_gate=True,
                min_top_score_override=thr_lgb_re2,
                is_faulty=True,
            ),
            "m5c_adr0011_fault_cov_360": _gate_stats(
                all_oof,
                "prob_calibrated",
                calibrated=True,
                apply_healthy_gate=True,
                min_top_score_override=thr_lgb_re2,
                is_faulty=True,
            ),
        },
        "per_suite": per_suite,
        "per_suite_unsupervised": per_suite_unsup,
        "artifact_sha256": artifact_sha,
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }
    return result


def _incident_modality_leaders(df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for inc_id, g in df.groupby("incident_id", sort=True):
        suite = str(g["_suite"].iloc[0]) if "_suite" in g.columns else str(g["dataset"].iloc[0])
        sys_id = (
            str(g["system_id"].iloc[0])
            if "system_id" in g.columns
            else suite.split("-")[-1].lower()
        )
        exc = float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else 0.0
        gt = ""
        if "_label" in g.columns:
            pos = g[g["_label"] == 1]
            if not pos.empty:
                gt = str(pos["candidate_service_id"].iloc[0])

        def _top(col: str, grp: pd.DataFrame = g, req_pos: bool = True) -> tuple[str, float, float]:
            if col not in grp.columns:
                return "", 0.0, 0.0
            s = grp.sort_values([col, "candidate_service_id"], ascending=[False, True])
            v1 = float(s[col].iloc[0])
            v2 = float(s[col].iloc[1]) if len(s) > 1 else 0.0
            if req_pos and v1 <= 0.0:
                return "", 0.0, 0.0
            return str(s["candidate_service_id"].iloc[0]), v1, v1 - v2

        m_svc, m_val, m_gap = _top("cusum_max")
        l_svc, l_val, l_gap = _top("log_template_jsd")
        t_svc, t_val, t_gap = _top("trace_self_p95_log_ratio")
        rows.append(
            {
                "incident_id": str(inc_id),
                "suite": suite,
                "system_id": sys_id,
                "exceedance": exc,
                "gt": gt,
                "m_svc": m_svc,
                "m_val": m_val,
                "m_gap": m_gap,
                "l_svc": l_svc,
                "l_val": l_val,
                "l_gap": l_gap,
                "t_svc": t_svc,
                "t_val": t_val,
                "t_gap": t_gap,
            }
        )
    return pd.DataFrame(rows)


def _calibrate_contradictions(
    faulty_raw: pd.DataFrame, placebo_raw: pd.DataFrame
) -> dict[str, Any]:
    # Use sparse-JSD masked features (min_count=10) so placebo logs aren't saturated at 1.0
    ff = _incident_modality_leaders(_mask_sparse_jsd(faulty_raw, 10))
    pf = _incident_modality_leaders(_mask_sparse_jsd(placebo_raw, 10))

    # Fit per-modality strong-signal thresholds strictly on RE2 quiet placebo windows
    re2_q = pf[
        (pf["suite"].str.startswith("RE2")) & (pf["exceedance"] < HEALTHY_EXCEEDANCE_THRESHOLD)
    ]
    q_levels = (0.95, 0.99)
    thresholds: dict[str, dict[str, float]] = {}
    for ql in q_levels:
        label = f"q{int(ql * 100)}"
        thresholds[label] = {
            "cusum_max": round(float(np.quantile(re2_q["m_val"], ql)), 4),
            "log_template_jsd": round(float(np.quantile(re2_q["l_val"], ql)), 4),
            "trace_self_p95_log_ratio": round(float(np.quantile(re2_q["t_val"], ql)), 4),
        }

    def _eval_rule(df: pd.DataFrame, thr: dict[str, float], min_gap_frac: float) -> dict[str, Any]:
        disagree = []
        gt_in_leaders = []
        for r in df.to_dict(orient="records"):
            leaders: dict[str, str] = {}
            if float(r["m_val"]) > max(thr["cusum_max"], 0.0) and float(
                r["m_gap"]
            ) >= min_gap_frac * max(float(r["m_val"]), 1e-9):
                leaders["metrics"] = str(r["m_svc"])
            if float(r["l_val"]) > max(thr["log_template_jsd"], 0.0) and float(
                r["l_gap"]
            ) >= min_gap_frac * max(float(r["l_val"]), 1e-9):
                leaders["logs"] = str(r["l_svc"])
            if float(r["t_val"]) > max(thr["trace_self_p95_log_ratio"], 0.0) and float(
                r["t_gap"]
            ) >= min_gap_frac * max(float(r["t_val"]), 1e-9):
                leaders["traces"] = str(r["t_svc"])
            is_dis = len(set(leaders.values())) >= 2
            disagree.append(is_dis)
            gt_in_leaders.append(is_dis and (str(r["gt"]) in set(leaders.values())))
        n = len(df)
        d = int(sum(disagree))
        g_hit = int(sum(gt_in_leaders))
        return {
            "n": n,
            "disagreement_count": d,
            "disagreement_rate": round(d / n, 4) if n else 0.0,
            "ci95": wilson_interval(d, n),
            "gt_among_disagreeing_leaders": g_hit,
        }

    grid: list[dict[str, Any]] = []
    for ql_name, thr in thresholds.items():
        for gap_f in (0.0, 0.2):
            row: dict[str, Any] = {
                "quiet_quantile": ql_name,
                "min_relative_margin": gap_f,
                "thresholds": thr,
                "placebo_re2_270": _eval_rule(pf[pf["suite"].str.startswith("RE2")], thr, gap_f),
                "placebo_re3_zero_shot_90": _eval_rule(
                    pf[pf["suite"].str.startswith("RE3")], thr, gap_f
                ),
                "faulty_all_360": _eval_rule(ff, thr, gap_f),
                "by_suite_faulty": {
                    s: _eval_rule(g, thr, gap_f) for s, g in ff.groupby("suite", sort=True)
                },
            }
            grid.append(row)

    # Also measure raw unaligned workflow.py threshold=0.5 for honest baseline comparison
    unaligned_thr = {"cusum_max": 0.5, "log_template_jsd": 0.5, "trace_self_p95_log_ratio": 0.5}
    return {
        "experiment_id": "exp_contradiction_calibration_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": int(len(ff) + len(pf)),
        "note": (
            "Thresholds fitted strictly on RE2 quiet placebo windows "
            "(exceedance < 0.15) with min_jsd_window_count=10."
        ),
        "re2_quiet_n": len(re2_q),
        "legacy_unaligned_0_5": {
            "thresholds": unaligned_thr,
            "placebo_all_360": _eval_rule(pf, unaligned_thr, 0.0),
            "faulty_all_360": _eval_rule(ff, unaligned_thr, 0.0),
        },
        "calibrated_grid": grid,
    }


def main() -> None:
    cfg = EvaluationConfig(
        experiment_id="exp_m5_prod_oof_serving_bundle_v2",
        data_config=Path("configs/data/rcaeval_re2ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob"),
        output_dir=Path("experiments/fusion/m5_prod_oof_v2"),
        artifacts_dir=Path("artifacts/m5_prod_v2"),
        cv_folds=5,
        random_seed=42,
    )
    re2_dfs = [pd.read_parquet(p).assign(_suite=ds) for ds, p in RE2_PATHS]
    re3_dfs = [pd.read_parquet(p).assign(_suite=ds) for ds, p in RE3_PATHS]
    re2_raw = pd.concat(re2_dfs, ignore_index=True)
    re3_raw = pd.concat(re3_dfs, ignore_index=True)
    placebo_raw = pd.read_parquet(PLACEBO_PATH)

    common_cols = (set(re2_raw.columns) & set(re3_raw.columns)) - {"_suite", "_oof_group"}
    for f in [*re2_dfs, *re3_dfs]:
        common_cols &= set(f.columns)
    shared_e6 = sorted(_feature_groups(sorted(common_cols))["E6_all_plus_topology"])
    shared_m = _modality_split_cols(sorted(common_cols))
    print(f"Shared E6: {len(shared_e6)}; splits: { {k: len(v) for k, v in shared_m.items()} }")

    v1 = _run_variant(
        "v1_unmasked_jsd",
        0,
        re2_raw,
        re3_raw,
        placebo_raw,
        shared_e6,
        shared_m,
        cfg,
        save_artifacts=False,
    )
    v1_m5c = v1["overall_served_metrics"]["M5C_tri_blend"]["acc_at_1"]
    v1_uns = v1["overall_served_metrics"]["unsupervised_blend"]["acc_at_1"]
    print(f"v1 done in {v1['runtime_seconds']}s | M5C={v1_m5c:.4f} | Unsup={v1_uns:.4f}")
    v2 = _run_variant(
        "v2_min10_jsd",
        10,
        re2_raw,
        re3_raw,
        placebo_raw,
        shared_e6,
        shared_m,
        cfg,
        save_artifacts=True,
    )
    v2_m5c = v2["overall_served_metrics"]["M5C_tri_blend"]["acc_at_1"]
    v2_uns = v2["overall_served_metrics"]["unsupervised_blend"]["acc_at_1"]
    print(f"v2 done in {v2['runtime_seconds']}s | M5C={v2_m5c:.4f} | Unsup={v2_uns:.4f}")

    comp = {
        "experiment_id": "exp_m5_prod_oof_serving_bundle_v2",
        "model_version": "M5C_tri_blend_oof_v2_jsd_min10",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": 360,
        "shared_e6_features": shared_e6,
        "v1_baseline": v1,
        "v2_challenger": v2,
        "deltas_v2_minus_v1": {
            m: {
                k: round(
                    float(v2["overall_served_metrics"][m][k])
                    - float(v1["overall_served_metrics"][m][k]),
                    6,
                )
                for k in (
                    "acc_at_1",
                    "acc_at_3",
                    "mrr",
                    "brier_score",
                    "brier_skill_vs_const",
                    "ece_10bin",
                )
            }
            for m in (
                "unsupervised_blend",
                "E6_lgbm",
                "E6_platt_lr",
                "M5B_listwise_mlp",
                "M5C_tri_blend",
            )
        },
    }
    out_v2 = Path("experiments/fusion/m5_prod_oof_v2/results.json")
    out_v2.parent.mkdir(parents=True, exist_ok=True)
    out_v2.write_text(json.dumps(comp, indent=2) + "\n", encoding="utf-8")
    v2_man = {**v2, "model_version": comp["model_version"], "shared_e6_features": shared_e6}
    Path("artifacts/m5_prod_v2/manifest.json").write_text(
        json.dumps(v2_man, indent=2) + "\n", encoding="utf-8"
    )

    # Contradiction calibration
    faulty_all = pd.concat([re2_raw, re3_raw], ignore_index=True)
    contra = _calibrate_contradictions(faulty_all, placebo_raw)
    out_c = Path("experiments/evaluation/contradiction_calibration_v1/results.json")
    out_c.parent.mkdir(parents=True, exist_ok=True)
    out_c.write_text(json.dumps(contra, indent=2) + "\n", encoding="utf-8")

    print("\n=== DELTAS (v2 min_count=10 minus v1 min_count=0) ===")
    print(json.dumps(comp["deltas_v2_minus_v1"], indent=2))
    print("\n=== HEALTHY-WINDOW GATES ===")
    for tag, d in (("v1", v1["healthy_window_gates"]), ("v2", v2["healthy_window_gates"])):
        print(
            f"  {tag}: unsup_fa={d['unsupervised_blend_adr0010_360']['rate']} "
            f"(cov={d['unsupervised_blend_fault_cov_360']['rate']}, "
            f"acc|ans={d['unsupervised_blend_fault_cov_360']['acc1_when_answered']}) | "
            f"lgb_thr={d['re2_quiet_threshold_lgbm_alpha05']} "
            f"re2->re3_fa={d['e6_lgbm_adr0011_re2_to_re3_90']['rate']} "
            f"loso_fa={d['e6_lgbm_adr0011_loso_360']['rate']} "
            f"m5c_cov={d['m5c_adr0011_fault_cov_360']['rate']} "
            f"(acc|ans={d['m5c_adr0011_fault_cov_360']['acc1_when_answered']})"
        )
    print("\n=== CONTRADICTION CALIBRATION ===")
    print(
        "  legacy_0.5:",
        contra["legacy_unaligned_0_5"]["placebo_all_360"]["disagreement_rate"],
        "placebo |",
        contra["legacy_unaligned_0_5"]["faulty_all_360"]["disagreement_rate"],
        "faulty",
    )
    for row in contra["calibrated_grid"]:
        print(
            f"  {row['quiet_quantile']} gap={row['min_relative_margin']}: "
            f"placebo_re2={row['placebo_re2_270']['disagreement_rate']} "
            f"placebo_re3={row['placebo_re3_zero_shot_90']['disagreement_rate']} | "
            f"faulty_all={row['faulty_all_360']['disagreement_rate']} "
            f"(gt_in_leaders={row['faulty_all_360']['gt_among_disagreeing_leaders']})"
        )


if __name__ == "__main__":
    main()
