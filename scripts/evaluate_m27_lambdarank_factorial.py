"""Milestone 27: Factorial isolation of LambdaRank healthy-window false alarms.

Protocol committed in docs/experiment_reports/milestone_27_lambdarank_factorial.md (4f939b0).
Reuses exact M26 anchors from experiments/evaluation/m26_invariant_lambdarank_v1/scores.parquet.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from build_m5_prod_v3_bundle import _mask_jsd
from evaluate_m26_invariant_lambdarank import _eval_variant, _metrics_for_col
from evaluate_openrca2_external import (
    BUNDLE,
    folds_by_group,
    load_tables,
    paired_difference,
    per_case,
)
from opsweave.common.silence import SILENCE_FEATURE_COLS
from opsweave.fusion.invariant_ranker import (
    RAW_SCALE_COLS,
    REL_FEATURE_COLS,
    add_invariant_relative_features,
)

OUT = Path("experiments/evaluation/m27_lambdarank_factorial_v1")
M26_SCORES = Path("experiments/evaluation/m26_invariant_lambdarank_v1/scores.parquet")
M26_JSON = Path("experiments/evaluation/m26_invariant_lambdarank_v1/results.json")
NEZHA_FEATS = Path("experiments/evaluation/nezha_external_v1/features.parquet")


def main() -> None:
    t0 = time.perf_counter()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    base_features = [str(f) for f in manifest["shared_e6_features"]]
    feat_m27a = sorted({*base_features, *REL_FEATURE_COLS})  # 69 + 16 = 85
    feat_m27b = sorted(
        {*(c for c in base_features if c not in RAW_SCALE_COLS), *REL_FEATURE_COLS}
    )  # 78
    feat_m27c = sorted(
        {*(c for c in base_features if c not in RAW_SCALE_COLS), *SILENCE_FEATURE_COLS}
    )  # 68
    print(
        f"Feature counts: m27a={len(feat_m27a)}, m27b={len(feat_m27b)}, m27c={len(feat_m27c)}",
        flush=True,
    )

    raw_tables = load_tables(base_features)
    nezha = _mask_jsd(pd.read_parquet(NEZHA_FEATS), 10).reset_index(drop=True)
    for col in base_features:
        if col not in nezha.columns:
            nezha[col] = 0.0
    nezha[base_features] = nezha[base_features].fillna(0.0)
    raw_tables["nezha"] = nezha

    all_needed = sorted({*base_features, *feat_m27a, *feat_m27b, *feat_m27c})
    tables: dict[str, pd.DataFrame] = {}
    for name, frame in raw_tables.items():
        enr = add_invariant_relative_features(frame)
        for col in all_needed:
            if col not in enr.columns:
                enr[col] = 0.0
        enr[all_needed] = enr[all_needed].fillna(0.0)
        tables[name] = enr

    # Load exact M26 anchors (zero re-runs)
    m26 = pd.read_parquet(M26_SCORES)
    keys = ["incident_id", "candidate_service_id"]
    anchor_cols = ["p_m5e_v3", "p_m26b", "p_m26c"]
    for name in ("re2", "re3", "orca", "nezha", "re2_healthy", "re3_healthy", "orca_healthy"):
        sub = m26[m26["table"] == name][[*keys, *anchor_cols]]
        merged = tables[name].merge(sub, on=keys, how="left")
        assert len(merged) == len(tables[name]) and merged["p_m5e_v3"].notna().all()
        tables[name] = merged

    re2_folds = folds_by_group(tables["re2"], tables["re2"]["_group"])

    print("Running ablation m27a_rel_only (85f)...", flush=True)
    tables, _ = _eval_variant("m27a", tables, feat_m27a, re2_folds, use_ranker=True)

    print("Running primary m27b_drop7_rel (78f + LOFO)...", flush=True)
    tables, lofo_b = _eval_variant(
        "m27b", tables, feat_m27b, re2_folds, use_ranker=True, run_lofo=True
    )

    print("Running ablation m27c_drop7_silence (68f)...", flush=True)
    tables, _ = _eval_variant("m27c", tables, feat_m27c, re2_folds, use_ranker=True)

    # Save scores parquet (gitignored)
    keep = ["incident_id", "candidate_service_id", "_label", "_fault", "_suite"]
    scols = [
        *anchor_cols,
        "p_m27a",
        "p_m27a_core",
        "p_m27b",
        "p_m27b_core",
        "p_m27c",
        "p_m27c_core",
    ]
    pd.concat(
        [tables[n][[*keep, *scols]].assign(table=n) for n in tables], ignore_index=True
    ).to_parquet(OUT / "scores.parquet", index=False)

    models = {
        "m5e_v3": _metrics_for_col(tables, "p_m5e_v3"),
        "m26b_lambdarank_69f": _metrics_for_col(tables, "p_m26b"),
        "m26c_invariant_84f": _metrics_for_col(tables, "p_m26c"),
        "m27a_rel_only_85f": _metrics_for_col(tables, "p_m27a"),
        "m27a_core": _metrics_for_col(tables, "p_m27a_core"),
        "m27b_drop7_rel_78f": _metrics_for_col(tables, "p_m27b", lofo_b),
        "m27b_core": _metrics_for_col(tables, "p_m27b_core", lofo_b),
        "m27c_drop7_silence_68f": _metrics_for_col(tables, "p_m27c"),
        "m27c_core": _metrics_for_col(tables, "p_m27c_core"),
    }

    diffs: dict[str, Any] = {}
    for n in ("re2", "re3", "orca", "nezha"):
        diffs[n] = paired_difference(per_case(tables[n], "p_m27b"), per_case(tables[n], "p_m5e_v3"))
    ext_b = pd.concat([per_case(tables["orca"], "p_m27b"), per_case(tables["nezha"], "p_m27b")])
    ext_v3 = pd.concat(
        [per_case(tables["orca"], "p_m5e_v3"), per_case(tables["nezha"], "p_m5e_v3")]
    )
    diffs["ext_pooled_538"] = paired_difference(ext_b, ext_v3)

    b_res = models["m27b_drop7_rel_78f"]
    v3_res = models["m5e_v3"]
    rule1 = bool(
        b_res["re2"]["acc_at_1"] >= 0.9333 - 0.01
        and b_res["re2_lofo_270"]["acc_at_1"] >= 0.9444 - 0.01
    )
    rule2 = bool(b_res["re3"]["acc_at_1"] >= 0.8222)
    rule3 = bool(
        diffs["ext_pooled_538"]["ci95"][0] > 0
        and diffs["orca"]["acc_at_1_change"] >= -0.01
        and diffs["nezha"]["acc_at_1_change"] >= -0.01
    )
    rule4 = bool(
        all(
            b_res["gates"][h]["rate"] <= v3_res["gates"][h]["rate"]
            for h in ("re2_healthy", "re3_healthy", "orca_healthy")
        )
    )

    report: dict[str, Any] = {
        "experiment_id": "exp_m27_lambdarank_factorial_v1",
        "dataset_name": "RE2,RE3,ORCA2-TT,ORCA2-HS,ORCA2-OTEL,NEZHA-OB,NEZHA-TT",
        "incident_count": 898,
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "protocol_commit": "4f939b0",
        "feature_counts": {
            "m27a_rel_only": len(feat_m27a),
            "m27b_drop7_rel": len(feat_m27b),
            "m27c_drop7_silence": len(feat_m27c),
        },
        "models": models,
        "m27b_minus_m5e_v3": diffs,
        "promotion_checks_m27b": {
            "rule1_re2_oof_and_lofo_retention": rule1,
            "rule2_re3_zero_shot_retention": rule2,
            "rule3_external_pooled_gain_no_drop": rule3,
            "rule4_healthy_fa_not_higher": rule4,
        },
        "promoted_m27b": bool(rule1 and rule2 and rule3 and rule4),
        "runtime_seconds": round(time.perf_counter() - t0, 2),
    }
    (OUT / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print("\n=== M27 FACTORIAL SUMMARY ===")
    for mk, mv in models.items():
        lofo_s = f"{mv['re2_lofo_270']['acc_at_1']:.4f}" if "re2_lofo_270" in mv else "  -   "
        gs = mv["gates"]
        print(
            f"  {mk:24s} RE2={mv['re2']['acc_at_1']:.4f} LOFO={lofo_s} "
            f"RE3={mv['re3']['acc_at_1']:.4f} ORCA={mv['orca']['acc_at_1']:.4f} "
            f"NEZHA={mv['nezha']['acc_at_1']:.4f} EXT={mv['ext_pooled_538']['acc_at_1']:.4f} "
            f"FA=({gs['re2_healthy']['supported']},{gs['re3_healthy']['supported']},{gs['orca_healthy']['supported']})"
        )
    print("  M27B checks:", report["promotion_checks_m27b"], "promoted=", report["promoted_m27b"])


if __name__ == "__main__":
    main()
