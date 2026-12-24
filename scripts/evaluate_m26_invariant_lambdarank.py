"""Milestone 26: Ablate system-invariant features + group-wise LambdaRank (RE2-only training).

Protocol committed in docs/experiment_reports/milestone_26_invariant_lambdarank.md (cf3f672).
RE3, OpenRCA 2.0, and Nezha are strictly held-out evaluation sets.
"""

from __future__ import annotations

import gc
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from build_m5_prod_v3_bundle import _eval_rule_a, _mask_jsd, _quiet_thr
from evaluate_openrca2_external import (
    BUNDLE,
    CFG,
    fit_recipe,
    folds_by_group,
    load_tables,
    paired_difference,
    per_case,
    summary,
)
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf
from opsweave.fusion.invariant_ranker import (
    PlattCalibratedRanker,
    add_invariant_relative_features,
    invariant_feature_names,
)
from opsweave.fusion.m5c_hybrid import _train_predict_listwise_fold
from opsweave.fusion.neural_ranker import _modality_split_cols
from opsweave.fusion.shift_gate import SchemaKnnShiftGate

OUT = Path("experiments/evaluation/m26_invariant_lambdarank_v1")
M21_SCORES = Path("experiments/evaluation/openrca2_external_v1/part2_scores.parquet")
NEZHA_FEATS = Path("experiments/evaluation/nezha_external_v1/features.parquet")


def _blend_4way(
    p_lgb: np.ndarray,
    p_rnk: np.ndarray,
    p_lr: np.ndarray,
    p_lst: np.ndarray,
    shifted: np.ndarray,
) -> np.ndarray:
    in_dom = 0.25 * (p_lgb + p_rnk + p_lr + p_lst)
    out_dom = (p_lgb + p_rnk + p_lst) / 3.0
    return np.asarray(np.where(shifted, out_dom, in_dom), dtype="float64")


def _blend_core_3way(
    p_lgb: np.ndarray,
    p_rnk: np.ndarray,
    p_lr: np.ndarray,
    shifted: np.ndarray,
) -> np.ndarray:
    in_dom = (p_lgb + p_rnk + p_lr) / 3.0
    out_dom = 0.5 * (p_lgb + p_rnk)
    return np.asarray(np.where(shifted, out_dom, in_dom), dtype="float64")


def _fit_predict_variant(
    train: pd.DataFrame,
    test: pd.DataFrame,
    features: list[str],
    *,
    use_ranker: bool,
) -> tuple[np.ndarray, np.ndarray | None]:
    x_tr = train[features].to_numpy(dtype="float64")
    y_tr = train["_label"].to_numpy(dtype="int64")
    g_tr = train["_group"].to_numpy()
    x_te = test[features].to_numpy(dtype="float64")

    p_lgb = np.asarray(_make_lgbm_clf(CFG).fit(x_tr, y_tr).predict_proba(x_te), dtype="float64")[
        :, 1
    ]
    p_lr = np.asarray(
        _fit_calibrated_lr(x_tr, y_tr, g_tr, CFG).predict_proba(x_te), dtype="float64"
    )[:, 1]
    cols = sorted({*features, "incident_id", "candidate_service_id", "_label"})
    split = _modality_split_cols([*features, "incident_id", "candidate_service_id", "_label"])
    p_lst, _ = _train_predict_listwise_fold(
        train[cols].reset_index(drop=True), test[cols].reset_index(drop=True), split
    )
    gate = SchemaKnnShiftGate.fit(train, k=5, quantile=0.95)
    km = gate.score_incidents(test)
    sh = np.asarray([km[str(i)][1] for i in test["incident_id"]], dtype=bool)
    if not use_ranker:
        return gate.blend_probabilities(
            p_lgbm=p_lgb, p_platt_lr=p_lr, p_listwise=p_lst, is_shifted=sh
        ), None
    rnk = PlattCalibratedRanker.fit(train, features, CFG)
    p_rnk = rnk.predict_proba(x_te)
    return _blend_4way(p_lgb, p_rnk, p_lr, p_lst, sh), _blend_core_3way(p_lgb, p_rnk, p_lr, sh)


def _eval_variant(
    name: str,
    tables: dict[str, pd.DataFrame],
    features: list[str],
    re2_folds: dict[str, int],
    *,
    use_ranker: bool,
    run_lofo: bool = False,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame | None]:
    re2, re2_h = tables["re2"], tables["re2_healthy"]
    f_arr = re2["incident_id"].map(re2_folds).to_numpy()
    fh_arr = re2_h["incident_id"].str.removesuffix(":placebo").map(re2_folds).to_numpy()

    out_col = f"p_{name}"
    core_col = f"p_{name}_core"
    for tbl in tables.values():
        tbl[out_col] = 0.0
        if use_ranker:
            tbl[core_col] = 0.0

    # 1. RE2 5-fold event-grouped OOF (faulty + healthy)
    for fi in range(CFG.cv_folds):
        tr = re2[f_arr != fi].reset_index(drop=True)
        te_f = re2[f_arr == fi]
        te_h = re2_h[fh_arr == fi]
        te = pd.concat([te_f, te_h], ignore_index=True)
        p_all, p_core = _fit_predict_variant(tr, te, features, use_ranker=use_ranker)
        sp = len(te_f)
        re2.loc[f_arr == fi, out_col] = p_all[:sp]
        re2_h.loc[fh_arr == fi, out_col] = p_all[sp:]
        if use_ranker and p_core is not None:
            re2.loc[f_arr == fi, core_col] = p_core[:sp]
            re2_h.loc[fh_arr == fi, core_col] = p_core[sp:]
        print(f"  {name}: RE2 fold {fi + 1}/{CFG.cv_folds}", flush=True)
        gc.collect()

    # 2. Pooled RE2 -> RE3, RE3_h, ORCA, ORCA_h, Nezha
    eval_names = ["re3", "re3_healthy", "orca", "orca_healthy", "nezha"]
    combo = pd.concat([tables[n] for n in eval_names], ignore_index=True)
    p_all, p_core = _fit_predict_variant(re2, combo, features, use_ranker=use_ranker)
    at = 0
    for en in eval_names:
        ln = len(tables[en])
        tables[en][out_col] = p_all[at : at + ln]
        if use_ranker and p_core is not None:
            tables[en][core_col] = p_core[at : at + ln]
        at += ln
    print(f"  {name}: pooled eval done", flush=True)
    gc.collect()

    lofo_df: pd.DataFrame | None = None
    if run_lofo:
        parts: list[pd.DataFrame] = []
        for hf in sorted(re2["_fault"].astype(str).unique().tolist()):
            tr = re2[re2["_fault"].astype(str) != hf].reset_index(drop=True)
            te = re2[re2["_fault"].astype(str) == hf].reset_index(drop=True)
            p_l, p_lc = _fit_predict_variant(tr, te, features, use_ranker=use_ranker)
            part = te[["incident_id", "candidate_service_id", "_label", "_fault", "_suite"]].copy()
            part[out_col] = p_l
            if use_ranker and p_lc is not None:
                part[core_col] = p_lc
            parts.append(part)
            print(f"  {name}: LOFO '{hf}' done", flush=True)
            gc.collect()
        lofo_df = pd.concat(parts, ignore_index=True)
    return tables, lofo_df


def _metrics_for_col(
    tables: dict[str, pd.DataFrame], col: str, lofo_df: pd.DataFrame | None = None
) -> dict[str, Any]:
    cases = {n: per_case(tables[n], col) for n in ("re2", "re3", "orca", "nezha")}
    cases["ext_pooled_538"] = pd.concat([cases["orca"], cases["nezha"]])
    out: dict[str, Any] = {n: summary(c) for n, c in cases.items()}
    if lofo_df is not None and col in lofo_df.columns:
        out["re2_lofo_270"] = summary(per_case(lofo_df, col))
    thr = _quiet_thr(tables["re2_healthy"], col)
    out["gates"] = {
        "min_top_score": thr,
        **{
            n: _eval_rule_a(tables[n], col, thr, is_placebo=n.endswith("healthy"))
            for n in ("re2", "re3", "orca", "nezha", "re2_healthy", "re3_healthy", "orca_healthy")
        },
    }
    return out


def main() -> None:
    t0 = time.perf_counter()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    base_features = [str(f) for f in manifest["shared_e6_features"]]
    inv_features = invariant_feature_names(base_features)
    print(f"Features: base={len(base_features)}, invariant={len(inv_features)}", flush=True)

    raw_tables = load_tables(base_features)
    # Add Nezha table (same _mask_jsd + invariant features)
    nezha = _mask_jsd(pd.read_parquet(NEZHA_FEATS), 10).reset_index(drop=True)
    for col in base_features:
        if col not in nezha.columns:
            nezha[col] = 0.0
    nezha[base_features] = nezha[base_features].fillna(0.0)
    raw_tables["nezha"] = nezha

    tables: dict[str, pd.DataFrame] = {}
    for name, frame in raw_tables.items():
        enr = add_invariant_relative_features(frame)
        all_needed = sorted({*base_features, *inv_features})
        for col in all_needed:
            if col not in enr.columns:
                enr[col] = 0.0
        enr[all_needed] = enr[all_needed].fillna(0.0)
        tables[name] = enr

    # Load exact M5E_v3 baseline scores (RE2/RE3/ORCA from M21, Nezha from stored bundle).
    m21 = pd.read_parquet(M21_SCORES)
    keys = ["incident_id", "candidate_service_id"]
    for name in ("re2", "re3", "orca", "re2_healthy", "re3_healthy", "orca_healthy"):
        sub = m21[m21["table"] == name][[*keys, "p_current"]].rename(
            columns={"p_current": "p_m5e_v3"}
        )
        merged = tables[name].merge(sub, on=keys, how="left")
        assert len(merged) == len(tables[name]) and merged["p_m5e_v3"].notna().all()
        tables[name] = merged
    scorer_v3 = fit_recipe(tables["re2"], base_features, stored=True)
    tables["nezha"]["p_m5e_v3"] = scorer_v3(
        tables["nezha"][[*base_features, "incident_id", "candidate_service_id", "_label"]]
    )

    re2_folds = folds_by_group(tables["re2"], tables["re2"]["_group"])

    print("Running ablation M26_A_invariant (84f, tri-blend)...", flush=True)
    tables, _ = _eval_variant("m26a", tables, inv_features, re2_folds, use_ranker=False)

    print("Running ablation M26_B_lambdarank (69f, 4-way w/ LambdaRank)...", flush=True)
    tables, _ = _eval_variant("m26b", tables, base_features, re2_folds, use_ranker=True)

    print(
        "Running primary M26_C_invariant_lambdarank (84f, 4-way w/ LambdaRank + LOFO)...",
        flush=True,
    )
    tables, lofo_c = _eval_variant(
        "m26c", tables, inv_features, re2_folds, use_ranker=True, run_lofo=True
    )

    # Save scored parquet (gitignored)
    keep = ["incident_id", "candidate_service_id", "_label", "_fault", "_suite"]
    score_cols = ["p_m5e_v3", "p_m26a", "p_m26b", "p_m26b_core", "p_m26c", "p_m26c_core"]
    pd.concat(
        [
            tables[n][[*keep, *[c for c in score_cols if c in tables[n].columns]]].assign(table=n)
            for n in tables
        ],
        ignore_index=True,
    ).to_parquet(OUT / "scores.parquet", index=False)

    results = {
        "m5e_v3": _metrics_for_col(tables, "p_m5e_v3"),
        "m26a_invariant": _metrics_for_col(tables, "p_m26a"),
        "m26b_lambdarank": _metrics_for_col(tables, "p_m26b"),
        "m26b_core": _metrics_for_col(tables, "p_m26b_core"),
        "m26c_invariant_lambdarank": _metrics_for_col(tables, "p_m26c", lofo_c),
        "m26c_core": _metrics_for_col(tables, "p_m26c_core", lofo_c),
    }

    # Exact paired diffs for primary candidate M26_C vs M5E_v3
    diffs: dict[str, Any] = {}
    for n in ("re2", "re3", "orca", "nezha"):
        diffs[n] = paired_difference(per_case(tables[n], "p_m26c"), per_case(tables[n], "p_m5e_v3"))
    ext_c = pd.concat([per_case(tables["orca"], "p_m26c"), per_case(tables["nezha"], "p_m26c")])
    ext_v3 = pd.concat(
        [per_case(tables["orca"], "p_m5e_v3"), per_case(tables["nezha"], "p_m5e_v3")]
    )
    diffs["ext_pooled_538"] = paired_difference(ext_c, ext_v3)

    # Pre-committed promotion rules (ONLY for M26_C)
    c_res = results["m26c_invariant_lambdarank"]
    v3_res = results["m5e_v3"]
    rule1 = bool(
        c_res["re2"]["acc_at_1"] >= 0.9333 - 0.01
        and c_res["re2_lofo_270"]["acc_at_1"] >= 0.9444 - 0.01
    )
    rule2 = bool(c_res["re3"]["acc_at_1"] >= 0.8222)
    rule3 = bool(
        diffs["ext_pooled_538"]["ci95"][0] > 0
        and diffs["orca"]["acc_at_1_change"] >= -0.01
        and diffs["nezha"]["acc_at_1_change"] >= -0.01
    )
    rule4 = bool(
        all(
            c_res["gates"][h]["rate"] <= v3_res["gates"][h]["rate"]
            for h in ("re2_healthy", "re3_healthy", "orca_healthy")
        )
    )

    report: dict[str, Any] = {
        "experiment_id": "exp_m26_invariant_lambdarank_v1",
        "dataset_name": "RE2,RE3,ORCA2-TT,ORCA2-HS,ORCA2-OTEL,NEZHA-OB,NEZHA-TT",
        "incident_count": 898,
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "protocol_commit": "cf3f672",
        "feature_counts": {"base": len(base_features), "invariant": len(inv_features)},
        "invariant_features": inv_features,
        "models": results,
        "m26c_minus_m5e_v3": diffs,
        "promotion_checks_m26c": {
            "rule1_re2_oof_and_lofo_retention": rule1,
            "rule2_re3_zero_shot_retention": rule2,
            "rule3_external_pooled_gain_no_drop": rule3,
            "rule4_healthy_fa_not_higher": rule4,
        },
        "promoted_m26c": bool(rule1 and rule2 and rule3 and rule4),
        "runtime_seconds": round(time.perf_counter() - t0, 2),
    }
    (OUT / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print("\n=== M26 SUMMARY ===")
    for mk, mv in results.items():
        lofo_s = f"{mv['re2_lofo_270']['acc_at_1']:.4f}" if "re2_lofo_270" in mv else "  -   "
        gs = mv["gates"]
        print(
            f"  {mk:26s} RE2={mv['re2']['acc_at_1']:.4f} LOFO={lofo_s} "
            f"RE3={mv['re3']['acc_at_1']:.4f} ORCA={mv['orca']['acc_at_1']:.4f} "
            f"NEZHA={mv['nezha']['acc_at_1']:.4f} EXT={mv['ext_pooled_538']['acc_at_1']:.4f} "
            f"FA=({gs['re2_healthy']['rate']:.4f},{gs['re3_healthy']['rate']:.4f},{gs['orca_healthy']['rate']:.4f})"
        )
    print("  M26_C checks:", report["promotion_checks_m26c"], "promoted=", report["promoted_m26c"])


if __name__ == "__main__":
    main()
