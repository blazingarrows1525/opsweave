"""Split & cross-conformal prediction sets (LAC & APS) for root-cause abstention."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _normalise_incident_probs(df: pd.DataFrame, score_col: str) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for inc_id, g in df.groupby("incident_id", sort=True):
        pos = g[g["_label"] == 1]
        if pos.empty:
            continue
        raw = np.clip(g[score_col].to_numpy(dtype="float64"), 0.0, None)
        s = float(raw.sum())
        probs = raw / s if s > 1e-12 else np.full(len(raw), 1.0 / max(1, len(raw)))
        svcs = g["candidate_service_id"].astype(str).tolist()
        y = g["_label"].to_numpy(dtype="int64")
        gt_idx = int(np.argmax(y))
        cases.append(
            {
                "incident_id": str(inc_id),
                "suite": str(g["_suite"].iloc[0]) if "_suite" in g.columns else "unknown",
                "services": svcs,
                "probs": probs,
                "gt_idx": gt_idx,
                "gt_service": svcs[gt_idx],
            }
        )
    return cases


def _lac_nonconformity(probs: np.ndarray, gt_idx: int) -> float:
    """Least Ambiguous set-valued Classifier (LAC) nonconformity score: 1 - p(y)."""
    return float(1.0 - probs[gt_idx])


def _aps_nonconformity(probs: np.ndarray, gt_idx: int) -> float:
    """Deterministic Adaptive Prediction Sets (APS) cumulative-mass score."""
    order = np.argsort(-probs, kind="mergesort")
    cum = 0.0
    for idx in order:
        cum += float(probs[int(idx)])
        if int(idx) == gt_idx:
            return cum
    return 1.0


def _conformal_quantile(scores: np.ndarray, alpha: float) -> float:
    """Finite-sample valid split-conformal quantile ceil((n+1)*(1-alpha))/n."""
    n = len(scores)
    if n == 0:
        return 1.0
    level = min(1.0, float(np.ceil((n + 1) * (1.0 - alpha)) / n))
    return float(np.quantile(scores, level, method="higher"))


def _predict_lac_set(case: dict[str, Any], q_hat: float) -> list[str]:
    thr = 1.0 - q_hat
    probs: np.ndarray = case["probs"]
    svcs: list[str] = case["services"]
    keep = [svcs[i] for i, p in enumerate(probs) if float(p) >= thr]
    return keep


def _predict_aps_set(case: dict[str, Any], q_hat: float) -> list[str]:
    probs: np.ndarray = case["probs"]
    svcs: list[str] = case["services"]
    order = np.argsort(-probs, kind="mergesort")
    out: list[str] = []
    cum = 0.0
    for idx in order:
        out.append(svcs[int(idx)])
        cum += float(probs[int(idx)])
        if cum >= q_hat:
            break
    return out


def _summarise_sets(cases: list[dict[str, Any]], pred_sets: list[list[str]]) -> dict[str, Any]:
    n = len(cases)
    if n == 0:
        return {"n_cases": 0}
    covered = [1.0 if c["gt_service"] in s else 0.0 for c, s in zip(cases, pred_sets, strict=True)]
    sizes = [len(s) for s in pred_sets]
    singleton_idx = [i for i, sz in enumerate(sizes) if sz == 1]
    empty_cnt = sum(1 for sz in sizes if sz == 0)
    singleton_acc = float(np.mean([covered[i] for i in singleton_idx])) if singleton_idx else None
    return {
        "n_cases": n,
        "empirical_coverage": round(float(np.mean(covered)), 4),
        "mean_set_size": round(float(np.mean(sizes)), 3),
        "median_set_size": round(float(np.median(sizes)), 1),
        "max_set_size": int(max(sizes)),
        "empty_set_rate": round(empty_cnt / n, 4),
        "singleton_rate": round(len(singleton_idx) / n, 4),
        "singleton_accuracy": round(singleton_acc, 4) if singleton_acc is not None else None,
        "shortlist_le3_rate": round(sum(1 for sz in sizes if 1 <= sz <= 3) / n, 4),
    }


def evaluate_conformal_ablation(
    re2_oof: pd.DataFrame,
    re3_df: pd.DataFrame,
    *,
    score_cols: tuple[str, ...] = ("p_m5b_listwise", "prob_calibrated", "p_lgbm"),
    alphas: tuple[float, ...] = (0.20, 0.10, 0.05, 0.01),
    n_folds: int = 5,
) -> dict[str, Any]:
    """Cross-conformal calibration on RE2 (in-domain) + split-conformal test on RE3 (OOD)."""
    results: dict[str, Any] = {}
    for col in score_cols:
        re2_cases = _normalise_incident_probs(re2_oof, col)
        re3_cases = _normalise_incident_probs(re3_df, col)
        n2 = len(re2_cases)
        # Deterministic interleaved fold assignment across sorted incidents
        fold_ids = np.asarray([i % n_folds for i in range(n2)], dtype="int64")

        col_res: dict[str, Any] = {}
        for alpha in alphas:
            target = round(1.0 - alpha, 2)
            lac_scores_all = np.asarray(
                [_lac_nonconformity(c["probs"], c["gt_idx"]) for c in re2_cases]
            )
            aps_scores_all = np.asarray(
                [_aps_nonconformity(c["probs"], c["gt_idx"]) for c in re2_cases]
            )

            re2_lac_sets: list[list[str]] = [[] for _ in range(n2)]
            re2_aps_sets: list[list[str]] = [[] for _ in range(n2)]
            for fi in range(n_folds):
                cal_mask = fold_ids != fi
                q_lac_f = _conformal_quantile(lac_scores_all[cal_mask], alpha)
                q_aps_f = _conformal_quantile(aps_scores_all[cal_mask], alpha)
                for idx in np.where(fold_ids == fi)[0]:
                    re2_lac_sets[int(idx)] = _predict_lac_set(re2_cases[int(idx)], q_lac_f)
                    re2_aps_sets[int(idx)] = _predict_aps_set(re2_cases[int(idx)], q_aps_f)

            q_lac_full = _conformal_quantile(lac_scores_all, alpha)
            q_aps_full = _conformal_quantile(aps_scores_all, alpha)
            re3_lac_sets = [_predict_lac_set(c, q_lac_full) for c in re3_cases]
            re3_aps_sets = [_predict_aps_set(c, q_aps_full) for c in re3_cases]

            col_res[f"target_{target:.2f}"] = {
                "alpha": alpha,
                "lac_q_hat_re2": round(q_lac_full, 5),
                "aps_q_hat_re2": round(q_aps_full, 5),
                "re2_in_domain_lac": _summarise_sets(re2_cases, re2_lac_sets),
                "re2_in_domain_aps": _summarise_sets(re2_cases, re2_aps_sets),
                "re3_ood_shift_lac": _summarise_sets(re3_cases, re3_lac_sets),
                "re3_ood_shift_aps": _summarise_sets(re3_cases, re3_aps_sets),
            }
        results[col] = col_res
    return results
