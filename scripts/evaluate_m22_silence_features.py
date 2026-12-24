"""Milestone 22: Evaluate baseline-relative silence features under whole-system holdout.

Rules are fixed in docs/experiment_reports/milestone_22_dead_service_visibility.md (commit db08162).
Compares:
  1. Primary (whole-system held out on OpenRCA 2.0):
       C0_loso (69 features) vs C2_loso (75 features = 69 + 6 silence features)
  2. Secondary (trained on RE2 only):
       M5E_v3 (69 features, from M21 part2_scores.parquet) vs C2_re2only (75 features)
  3. Diagnostic: C2_loso trees-only, strictly-unseen systems (ORCA2-HS + ORCA2-OTEL),
     LOFO on RE2 (270 cases), and answers at 5% false alarms.
"""

from __future__ import annotations

import gc
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from build_m5_prod_v3_bundle import _eval_rule_a, _quiet_thr
from evaluate_openrca2_external import (
    BUNDLE,
    CFG,
    _answers_at,
    breakdown,
    cross_validate,
    fit_recipe,
    folds_by_group,
    load_tables,
    paired_difference,
    per_case,
    summary,
)
from opsweave.common.silence import SILENCE_FEATURE_COLS, add_silence_features
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf
from opsweave.fusion.m5c_hybrid import _train_predict_listwise_fold
from opsweave.fusion.neural_ranker import _modality_split_cols
from opsweave.fusion.shift_gate import SchemaKnnShiftGate

OUT = Path("experiments/evaluation/m22_silence_features_v1")
M21_SCORES = Path("experiments/evaluation/openrca2_external_v1/part2_scores.parquet")
M21_PART3 = Path("experiments/evaluation/openrca2_external_v1/part3_unseen_system_exploratory.json")


def _fit_predict_loso(
    re2: pd.DataFrame,
    orca: pd.DataFrame,
    healthy: pd.DataFrame,
    features: list[str],
    *,
    col: str,
    trees_col: str | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None]:
    p_orca = np.zeros(len(orca), dtype="float64")
    p_healthy = np.zeros(len(healthy), dtype="float64")
    t_orca = np.zeros(len(orca), dtype="float64") if trees_col else None
    t_healthy = np.zeros(len(healthy), dtype="float64") if trees_col else None
    for system in sorted(orca["_suite"].unique()):
        train = pd.concat([re2, orca[orca["_suite"] != system]], ignore_index=True)
        rows = (orca["_suite"] == system).to_numpy()
        quiet = (healthy["_suite"] == system).to_numpy()
        test = pd.concat([orca[rows], healthy[quiet]], ignore_index=True)
        split = int(rows.sum())
        scores = fit_recipe(train, features)(test)
        p_orca[rows] = scores[:split]
        p_healthy[quiet] = scores[split:]
        if t_orca is not None and t_healthy is not None:
            trees = _make_lgbm_clf(CFG).fit(
                train[features].to_numpy(dtype="float64"), train["_label"].to_numpy(dtype="int64")
            )
            t_scores = np.asarray(
                trees.predict_proba(test[features].to_numpy(dtype="float64")), dtype="float64"
            )[:, 1]
            t_orca[rows] = t_scores[:split]
            t_healthy[quiet] = t_scores[split:]
        print(f"  {col}: left out {system}", flush=True)
        gc.collect()
    return p_orca, p_healthy, t_orca, t_healthy


def _lofo_re2(re2: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    split = _modality_split_cols([*features, "incident_id", "candidate_service_id", "_label"])
    cols = sorted({*features, "incident_id", "candidate_service_id", "_label"})
    parts: list[pd.DataFrame] = []
    for hf in sorted(re2["_fault"].astype(str).unique().tolist()):
        tr = re2[re2["_fault"].astype(str) != hf].reset_index(drop=True)
        te = re2[re2["_fault"].astype(str) == hf].reset_index(drop=True)
        x_tr = tr[features].to_numpy(dtype="float64")
        y_tr = tr["_label"].to_numpy(dtype="int64")
        g_tr = tr["_group"].to_numpy()
        x_te = te[features].to_numpy(dtype="float64")
        p_lgb = np.asarray(
            _make_lgbm_clf(CFG).fit(x_tr, y_tr).predict_proba(x_te), dtype="float64"
        )[:, 1]
        p_lr = np.asarray(
            _fit_calibrated_lr(x_tr, y_tr, g_tr, CFG).predict_proba(x_te), dtype="float64"
        )[:, 1]
        p_lst, _ = _train_predict_listwise_fold(tr[cols], te[cols], split)
        gate = SchemaKnnShiftGate.fit(tr, k=5, quantile=0.95)
        km = gate.score_incidents(te)
        sh = np.asarray([km[str(i)][1] for i in te["incident_id"]], dtype=bool)
        part = te[["incident_id", "candidate_service_id", "_label", "_fault", "_suite"]].copy()
        part["p_c2_lofo"] = gate.blend_probabilities(
            p_lgbm=p_lgb, p_platt_lr=p_lr, p_listwise=p_lst, is_shifted=sh
        )
        parts.append(part)
        print(f"  RE2 LOFO '{hf}' done", flush=True)
        gc.collect()
    return pd.concat(parts, ignore_index=True)


def _split_pod_failure(cases: pd.DataFrame) -> dict[str, Any]:
    pod = cases["fault"] == "PodFailure"
    return {
        "all": summary(cases),
        "pod_failure": summary(cases[pod]),
        "non_pod_failure": summary(cases[~pod]),
    }


def _gates_for(tables: dict[str, pd.DataFrame], col: str, thr: float) -> dict[str, Any]:
    out: dict[str, Any] = {"min_top_score": thr}
    for name in ("re2", "re3", "orca", "re2_healthy", "re3_healthy", "orca_healthy"):
        if name in tables and col in tables[name].columns:
            out[name] = _eval_rule_a(tables[name], col, thr, is_placebo=name.endswith("healthy"))
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    base_features = [str(f) for f in manifest["shared_e6_features"]]
    new_features = sorted({*base_features, *SILENCE_FEATURE_COLS})
    print(f"Features: baseline={len(base_features)}, m22={len(new_features)}", flush=True)

    raw_tables = load_tables(base_features)
    tables: dict[str, pd.DataFrame] = {}
    for name, frame in raw_tables.items():
        enriched = add_silence_features(frame)
        enriched[new_features] = enriched[new_features].fillna(0.0)
        tables[name] = enriched

    # Reuse exact M21 Part 2 stored predictions for M5E_v3 (no re-run).
    m21 = pd.read_parquet(M21_SCORES)
    keys = ["incident_id", "candidate_service_id"]
    for name in ("re2", "re3", "orca", "re2_healthy", "re3_healthy", "orca_healthy"):
        sub = m21[m21["table"] == name][[*keys, "p_current"]].rename(
            columns={"p_current": "p_m5e_v3"}
        )
        merged = tables[name].merge(sub, on=keys, how="left")
        assert len(merged) == len(tables[name]) and merged["p_m5e_v3"].notna().all(), (
            f"M21 alignment failed on {name}"
        )
        tables[name] = merged

    re2, orca, orca_h = tables["re2"], tables["orca"], tables["orca_healthy"]

    # 1. Primary: whole-system held out (C0_loso 69f vs C2_loso 75f)
    print("Running C0_loso (69 features)...", flush=True)
    c0_o, c0_h, _, _ = _fit_predict_loso(re2, orca, orca_h, base_features, col="p_c0_loso")
    orca["p_c0_loso"], orca_h["p_c0_loso"] = c0_o, c0_h

    print("Running C2_loso (75 features)...", flush=True)
    c2_o, c2_h, c2t_o, c2t_h = _fit_predict_loso(
        re2, orca, orca_h, new_features, col="p_c2_loso", trees_col="p_c2_trees_loso"
    )
    orca["p_c2_loso"], orca_h["p_c2_loso"] = c2_o, c2_h
    assert c2t_o is not None and c2t_h is not None
    orca["p_c2_trees_loso"], orca_h["p_c2_trees_loso"] = c2t_o, c2t_h

    # Check reproduction vs M21 Part 3 (C0_loso vs p_c1 stored in part3 json)
    m21_p3 = json.loads(M21_PART3.read_text(encoding="utf-8"))
    m21_c1_acc = float(m21_p3["p_c1"]["whole_system_left_out"]["all"]["acc_at_1"])

    # 2. Secondary: C2_re2only (75 features, trained strictly on RE2)
    print("Running C2_re2only RE2 5-fold OOF...", flush=True)
    re2_folds = folds_by_group(re2, re2["_group"])
    re2["p_c2_re2only"], tables["re2_healthy"]["p_c2_re2only"] = cross_validate(
        re2, tables["re2_healthy"], None, re2_folds, new_features
    )
    gc.collect()

    print("Running C2_re2only pooled RE2 -> RE3 & OpenRCA 2.0...", flush=True)
    zero_names = ["re3", "re3_healthy", "orca", "orca_healthy"]
    cols = [*new_features, "incident_id", "candidate_service_id", "_label"]
    scores = fit_recipe(re2, new_features)(
        pd.concat([tables[n][cols] for n in zero_names], ignore_index=True)
    )
    at = 0
    for name in zero_names:
        tables[name]["p_c2_re2only"] = scores[at : at + len(tables[name])]
        at += len(tables[name])
    gc.collect()

    print("Running C2_re2only LOFO on RE2...", flush=True)
    lofo_df = _lofo_re2(re2, new_features)

    # Case-level tables & strictly-unseen subset (ORCA2-HS + ORCA2-OTEL)
    unseen_suites = ("ORCA2-HS", "ORCA2-OTEL")
    orca_c0 = per_case(orca, "p_c0_loso")
    orca_c2 = per_case(orca, "p_c2_loso")
    orca_c2t = per_case(orca, "p_c2_trees_loso")
    orca_v3 = per_case(orca, "p_m5e_v3")
    orca_c2r = per_case(orca, "p_c2_re2only")
    re2_v3 = per_case(tables["re2"], "p_m5e_v3")
    re2_c2r = per_case(tables["re2"], "p_c2_re2only")
    re3_v3 = per_case(tables["re3"], "p_m5e_v3")
    re3_c2r = per_case(tables["re3"], "p_c2_re2only")
    lofo_c2 = per_case(lofo_df, "p_c2_lofo")

    pod_mask = orca_c2["fault"] == "PodFailure"
    unseen_mask = orca_c2["suite"].isin(unseen_suites)

    loso_diff_all = paired_difference(orca_c2, orca_c0)
    loso_diff_pod = paired_difference(orca_c2[pod_mask], orca_c0[pod_mask])
    loso_diff_non_pod = paired_difference(orca_c2[~pod_mask], orca_c0[~pod_mask])
    loso_diff_unseen = paired_difference(orca_c2[unseen_mask], orca_c0[unseen_mask])
    re2_diff = paired_difference(re2_c2r, re2_v3)
    re3_diff = paired_difference(re3_c2r, re3_v3)
    orca_zs_diff = paired_difference(orca_c2r, orca_v3)

    # Gates: threshold strictly from quiet RE2 healthy windows (alpha=0.05) + dual gate.
    thr_v3 = _quiet_thr(tables["re2_healthy"], "p_m5e_v3")
    thr_c2 = _quiet_thr(tables["re2_healthy"], "p_c2_re2only")
    gates_v3 = _gates_for(tables, "p_m5e_v3", thr_v3)
    gates_c2_re2only = _gates_for(tables, "p_c2_re2only", thr_c2)
    gates_c0_loso = _gates_for(tables, "p_c0_loso", thr_v3)
    gates_c2_loso = _gates_for(tables, "p_c2_loso", thr_c2)

    healthy_sets = ("re2_healthy", "re3_healthy", "orca_healthy")
    rule1 = bool(loso_diff_all["ci95"][0] > 0)
    rule2 = bool(
        loso_diff_pod["acc_at_1_change"] >= 0.10 and loso_diff_non_pod["acc_at_1_change"] >= -0.02
    )
    rule3 = bool(re2_diff["acc_at_1_change"] >= -0.01 and re3_diff["acc_at_1_change"] >= -0.02)
    rule4_loso = bool(
        gates_c2_loso["orca_healthy"]["rate"] <= gates_c0_loso["orca_healthy"]["rate"]
    )
    rule4_re2only = bool(
        all(gates_c2_re2only[h]["rate"] <= gates_v3[h]["rate"] for h in healthy_sets)
    )
    rule4 = bool(rule4_loso and rule4_re2only)

    # Persist scores parquet (gitignored) and results json (committed).
    score_frames = []
    keep_base = ["incident_id", "candidate_service_id", "_label", "_fault", "_suite"]
    for name in ("re2", "re3", "orca", *healthy_sets):
        extra = [
            c
            for c in ("p_m5e_v3", "p_c2_re2only", "p_c0_loso", "p_c2_loso", "p_c2_trees_loso")
            if c in tables[name].columns
        ]
        score_frames.append(tables[name][[*keep_base, *extra]].assign(table=name))
    pd.concat(score_frames, ignore_index=True).to_parquet(OUT / "scores.parquet", index=False)

    report: dict[str, Any] = {
        "experiment_id": "exp_m22_silence_features_v1",
        "dataset_name": "RE2,RE3,ORCA2-TT,ORCA2-HS,ORCA2-OTEL",
        "incident_count": int(len(re2_c2r) + len(re3_c2r) + len(orca_c2)),
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "protocol_commit": "db08162",
        "feature_counts": {"baseline": len(base_features), "m22": len(new_features)},
        "new_features": list(SILENCE_FEATURE_COLS),
        "reproduction_check": {
            "c0_loso_acc_at_1": summary(orca_c0)["acc_at_1"],
            "m21_part3_p_c1_acc_at_1": m21_c1_acc,
            "diff": round(summary(orca_c0)["acc_at_1"] - m21_c1_acc, 4),
        },
        "primary_loso": {
            "c0_loso_69f": breakdown(orca_c0) | _split_pod_failure(orca_c0),
            "c2_loso_75f": breakdown(orca_c2) | _split_pod_failure(orca_c2),
            "c2_trees_loso_75f": breakdown(orca_c2t) | _split_pod_failure(orca_c2t),
            "strictly_unseen_hs_otel": {
                "c0_loso_69f": summary(orca_c0[unseen_mask]),
                "c2_loso_75f": summary(orca_c2[unseen_mask]),
                "c2_minus_c0": loso_diff_unseen,
            },
            "c2_minus_c0_all": loso_diff_all,
            "c2_minus_c0_pod_failure": loso_diff_pod,
            "c2_minus_c0_non_pod_failure": loso_diff_non_pod,
            "answers_at_5pct_fa_optimistic": {
                "c0_loso_69f": _answers_at(orca, orca_h, "p_c0_loso", 0.05),
                "c2_loso_75f": _answers_at(orca, orca_h, "p_c2_loso", 0.05),
                "c2_trees_loso_75f": _answers_at(orca, orca_h, "p_c2_trees_loso", 0.05),
            },
        },
        "secondary_re2only": {
            "m5e_v3_re2": summary(re2_v3),
            "c2_re2only_re2": summary(re2_c2r),
            "re2_diff": re2_diff,
            "m5e_v3_re3": summary(re3_v3),
            "c2_re2only_re3": summary(re3_c2r),
            "re3_diff": re3_diff,
            "m5e_v3_orca_zs": breakdown(orca_v3) | _split_pod_failure(orca_v3),
            "c2_re2only_orca_zs": breakdown(orca_c2r) | _split_pod_failure(orca_c2r),
            "orca_zs_diff": orca_zs_diff,
            "orca_zs_pod_diff": paired_difference(orca_c2r[pod_mask], orca_v3[pod_mask]),
            "c2_re2only_lofo_re2": summary(lofo_c2),
        },
        "gates": {
            "m5e_v3": gates_v3,
            "c2_re2only": gates_c2_re2only,
            "c0_loso": gates_c0_loso,
            "c2_loso": gates_c2_loso,
        },
        "promotion_checks": {
            "rule1_loso_overall_gain": rule1,
            "rule2_pod_failure_gain_no_collapse": rule2,
            "rule3_rcaeval_regression_guard": rule3,
            "rule4_false_alarms_not_higher": rule4,
            "rule4_detail": {"loso_orca_healthy": rule4_loso, "re2only_all_three": rule4_re2only},
        },
        "promoted": bool(rule1 and rule2 and rule3 and rule4),
    }
    (OUT / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print("\n=== M22 SUMMARY ===")
    print(
        "LOSO all:", summary(orca_c0)["acc_at_1"], "->", summary(orca_c2)["acc_at_1"], loso_diff_all
    )
    print("LOSO PodFailure:", loso_diff_pod)
    print("LOSO non-PodFailure:", loso_diff_non_pod)
    print("RE2 OOF:", re2_diff, "| RE3 ZS:", re3_diff, "| ORCA ZS:", orca_zs_diff)
    print("Promotion:", report["promotion_checks"], "promoted=", report["promoted"])


if __name__ == "__main__":
    main()
