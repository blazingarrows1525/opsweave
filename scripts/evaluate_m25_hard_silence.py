"""Milestone 25: Evaluate zero-training hard-silence detector across all 4 datasets.

Protocol committed in docs/experiment_reports/milestone_25_hard_silence_detector.md (f485d3d).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from evaluate_openrca2_external import (
    BUNDLE,
    fit_recipe,
    load_tables,
    paired_difference,
    per_case,
    summary,
)
from opsweave.common.silence import detect_hard_silent_service
from opsweave.evaluation.no_fault import wilson_interval

OUT = Path("experiments/evaluation/m25_hard_silence_v1")
M21_SCORES = Path("experiments/evaluation/openrca2_external_v1/part2_scores.parquet")
NEZHA_FEATS = Path("experiments/evaluation/nezha_external_v1/features.parquet")


def _apply_s1(df: pd.DataFrame, base_col: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    out = df.copy()
    out["p_s1"] = out[base_col].to_numpy(dtype="float64")
    triggers = 0
    hits_on_faulty = 0
    n_inc = 0
    for _, g in out.groupby("incident_id", sort=True):
        n_inc += 1
        svcs = g["candidate_service_id"].astype(str).tolist()
        ns = g["trace_norm_spans"].to_numpy(dtype="float64")
        fs = g["trace_fault_spans"].to_numpy(dtype="float64")
        dead = detect_hard_silent_service(svcs, ns, fs)
        if dead is None:
            continue
        triggers += 1
        pos_idx = g.index[g["candidate_service_id"].astype(str) == dead]
        top_score = float(g[base_col].max())
        out.loc[pos_idx, "p_s1"] = top_score + 1.0
        if "_label" in g.columns and int(g.loc[pos_idx, "_label"].iloc[0]) == 1:
            hits_on_faulty += 1
    stats: dict[str, Any] = {
        "n": n_inc,
        "triggers": triggers,
        "trigger_rate": round(triggers / n_inc, 4) if n_inc else 0.0,
        "trigger_rate_ci95": wilson_interval(triggers, n_inc),
        "trigger_precision_when_faulty": (
            round(hits_on_faulty / triggers, 4) if triggers else None
        ),
        "trigger_hits": hits_on_faulty,
    }
    return out, stats


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    features = [str(f) for f in manifest["shared_e6_features"]]
    tables = load_tables(features)

    # Align M21 stored M5E_v3 scores on re2, re3, orca and their healthy sets.
    m21 = pd.read_parquet(M21_SCORES)
    keys = ["incident_id", "candidate_service_id"]
    for name in ("re2", "re3", "orca", "re2_healthy", "re3_healthy", "orca_healthy"):
        sub = m21[m21["table"] == name][[*keys, "p_current"]].rename(
            columns={"p_current": "p_m5e_v3"}
        )
        merged = tables[name].merge(sub, on=keys, how="left")
        assert len(merged) == len(tables[name]) and merged["p_m5e_v3"].notna().all()
        tables[name] = merged

    # Score Nezha features with exact stored M5E_v3 (no retraining).
    nezha = pd.read_parquet(NEZHA_FEATS)
    for col in features:
        if col not in nezha.columns:
            nezha[col] = 0.0
    nezha[features] = nezha[features].fillna(0.0)
    scorer = fit_recipe(tables["re2"], features, stored=True)
    nezha["p_m5e_v3"] = scorer(nezha[[*features, "incident_id", "candidate_service_id", "_label"]])
    tables["nezha"] = nezha

    trigger_stats: dict[str, Any] = {}
    diffs: dict[str, Any] = {}
    accs: dict[str, Any] = {}
    s1_tables: dict[str, pd.DataFrame] = {}

    for name in ("re2", "re3", "orca", "nezha", "re2_healthy", "re3_healthy", "orca_healthy"):
        s1_df, st = _apply_s1(tables[name], "p_m5e_v3")
        s1_tables[name] = s1_df
        trigger_stats[name] = st
        if not name.endswith("healthy"):
            base_c = per_case(s1_df, "p_m5e_v3")
            s1_c = per_case(s1_df, "p_s1")
            accs[name] = {"m5e_v3": summary(base_c), "s1": summary(s1_c)}
            diffs[name] = paired_difference(s1_c, base_c)

    # OpenRCA 2.0 PodFailure / non-PodFailure / per-system breakdown
    orca_base = per_case(s1_tables["orca"], "p_m5e_v3")
    orca_s1 = per_case(s1_tables["orca"], "p_s1")
    pod = orca_base["fault"] == "PodFailure"
    orca_split = {
        "pod_failure": {
            "m5e_v3": summary(orca_base[pod]),
            "s1": summary(orca_s1[pod]),
            "diff": paired_difference(orca_s1[pod], orca_base[pod]),
        },
        "non_pod_failure": {
            "m5e_v3": summary(orca_base[~pod]),
            "s1": summary(orca_s1[~pod]),
            "diff": paired_difference(orca_s1[~pod], orca_base[~pod]),
        },
        "by_system": {
            str(k): {
                "m5e_v3": summary(orca_base[orca_base["suite"] == k]),
                "s1": summary(orca_s1[orca_s1["suite"] == k]),
                "diff": paired_difference(
                    orca_s1[orca_s1["suite"] == k], orca_base[orca_base["suite"] == k]
                ),
            }
            for k in sorted(orca_base["suite"].unique())
        },
    }

    rule1 = bool(diffs["orca"]["acc_at_1_change"] >= 0.05 and diffs["orca"]["ci95"][0] > 0)
    rule2 = bool(orca_split["pod_failure"]["diff"]["acc_at_1_change"] >= 0.30)
    rule3 = bool(
        orca_split["non_pod_failure"]["diff"]["acc_at_1_change"] >= -0.01
        and diffs["re2"]["acc_at_1_change"] >= -0.01
        and diffs["re3"]["acc_at_1_change"] >= -0.01
        and diffs["nezha"]["acc_at_1_change"] >= -0.01
    )
    rule4 = bool(
        all(
            trigger_stats[h]["trigger_rate"] <= 0.02
            for h in ("re2_healthy", "re3_healthy", "orca_healthy")
        )
    )

    report: dict[str, Any] = {
        "experiment_id": "exp_m25_hard_silence_v1",
        "dataset_name": "RE2,RE3,ORCA2-TT,ORCA2-HS,ORCA2-OTEL,NEZHA-OB,NEZHA-TT",
        "incident_count": 898,
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "protocol_commit": "f485d3d",
        "parameters": {
            "min_norm_spans": 50,
            "min_peer_survival": 0.25,
            "min_expected_spans": 20.0,
            "max_alive_ratio": 0.02,
            "unique_match_required": True,
        },
        "trigger_stats": trigger_stats,
        "accuracy": accs,
        "paired_diffs": diffs,
        "orca_breakdown": orca_split,
        "promotion_checks": {
            "rule1_orca_overall_gain": rule1,
            "rule2_pod_failure_gain": rule2,
            "rule3_no_collateral_regression": rule3,
            "rule4_healthy_trigger_le_2pct": rule4,
        },
        "promoted_s1": bool(rule1 and rule2 and rule3 and rule4),
        "advisory_s2_eligible": rule4,
    }
    (OUT / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print("=== M25 HARD-SILENCE SUMMARY ===")
    for k in ("re2", "re3", "orca", "nezha"):
        print(
            f"  {k:6s}: {accs[k]['m5e_v3']['acc_at_1']:.4f} -> "
            f"{accs[k]['s1']['acc_at_1']:.4f} diff={diffs[k]}"
        )
    print("  ORCA PodFailure:", orca_split["pod_failure"]["diff"])
    print("  ORCA non-PodFailure:", orca_split["non_pod_failure"]["diff"])
    print(
        "  ORCA by_system:",
        {
            k: (v["m5e_v3"]["acc_at_1"], v["s1"]["acc_at_1"])
            for k, v in orca_split["by_system"].items()
        },
    )
    print(
        "  Healthy triggers:",
        {
            h: (
                trigger_stats[h]["triggers"],
                trigger_stats[h]["n"],
                trigger_stats[h]["trigger_rate"],
            )
            for h in ("re2_healthy", "re3_healthy", "orca_healthy")
        },
    )
    print(
        "  Faulty triggers:",
        {
            k: (trigger_stats[k]["triggers"], trigger_stats[k]["trigger_precision_when_faulty"])
            for k in ("re2", "re3", "orca", "nezha")
        },
    )
    print(
        "  Checks:",
        report["promotion_checks"],
        "promoted_s1=",
        report["promoted_s1"],
        "s2=",
        report["advisory_s2_eligible"],
    )


if __name__ == "__main__":
    main()
