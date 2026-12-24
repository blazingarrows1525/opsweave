"""Milestone 28: Evaluate decoupled ordering (drop-7) + confidence gate (keep-7 LambdaRank).

Protocol committed in docs/experiment_reports/milestone_28_decoupled_order_conf.md (01af18f).
Reuses exact RE2-trained predictions from M27 scores.parquet (zero retraining).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from build_m5_prod_v3_bundle import _quiet_thr
from evaluate_openrca2_external import BUNDLE, load_tables, per_case, summary
from opsweave.evaluation.no_fault import wilson_interval
from opsweave.verification.verifier import (
    QUIET_CALIBRATED_MIN_TOP_SCORE,
    evaluate_evidence_sufficiency,
)

OUT = Path("experiments/evaluation/m28_decoupled_gate_v1")
M27_SCORES = Path("experiments/evaluation/m27_lambdarank_factorial_v1/scores.parquet")
M27_JSON = Path("experiments/evaluation/m27_lambdarank_factorial_v1/results.json")
NEZHA_FEATS = Path("experiments/evaluation/nezha_external_v1/features.parquet")


def _eval_decoupled_gate(
    df: pd.DataFrame,
    order_col: str,
    conf_col: str,
    thr_order: float,
    thr_conf: float,
    *,
    is_placebo: bool,
    require_consensus: bool = False,
) -> dict[str, Any]:
    n = ans = ok = 0
    for _, g in df.groupby("incident_id", sort=True):
        n += 1
        mods = ["metrics"]
        if "has_logs" in g.columns and float(g["has_logs"].max()) > 0:
            mods.append("logs")
        if "has_traces" in g.columns and float(g["has_traces"].max()) > 0:
            mods.append("traces")
        exc = float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else 0.0

        svcs = g["candidate_service_id"].astype(str).tolist()
        ranked_order = sorted(
            zip(svcs, g[order_col].to_numpy(dtype="float64").tolist(), strict=True),
            key=lambda x: (-x[1], x[0]),
        )
        ranked_conf = sorted(
            zip(svcs, g[conf_col].to_numpy(dtype="float64").tolist(), strict=True),
            key=lambda x: (-x[1], x[0]),
        )
        dec_order = evaluate_evidence_sufficiency(
            ranked_candidates=ranked_order,
            modalities_present=mods,
            supporting_signal_count=len(mods),
            contradiction_count=0,
            incident_exceedance=exc,
            score_is_calibrated=True,
            min_top_score=thr_order,
            quiet_calibrated_min_top_score=QUIET_CALIBRATED_MIN_TOP_SCORE,
        )
        dec_conf = evaluate_evidence_sufficiency(
            ranked_candidates=ranked_conf,
            modalities_present=mods,
            supporting_signal_count=len(mods),
            contradiction_count=0,
            incident_exceedance=exc,
            score_is_calibrated=True,
            min_top_score=thr_conf,
            quiet_calibrated_min_top_score=QUIET_CALIBRATED_MIN_TOP_SCORE,
        )
        ok_consensus = (not require_consensus) or (ranked_order[0][0] == ranked_conf[0][0])
        if (
            dec_order.status == "SUPPORTED_HYPOTHESIS"
            and dec_conf.status == "SUPPORTED_HYPOTHESIS"
            and ok_consensus
        ):
            ans += 1
            if not is_placebo:
                pos = g[g["_label"] == 1]
                if not pos.empty and ranked_order[0][0] == str(pos["candidate_service_id"].iloc[0]):
                    ok += 1
    res: dict[str, Any] = {
        "n": n,
        "supported": ans,
        "rate": round(ans / n, 4) if n else 0.0,
        "ci95": wilson_interval(ans, n),
    }
    if not is_placebo:
        res["acc1_when_answered"] = round(ok / ans, 4) if ans else 0.0
    return res


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    base_features = [str(f) for f in manifest["shared_e6_features"]]
    tables = load_tables(base_features)
    nezha = pd.read_parquet(NEZHA_FEATS)
    tables["nezha"] = nezha

    m27 = pd.read_parquet(M27_SCORES)
    m27_meta = json.loads(M27_JSON.read_text(encoding="utf-8"))
    keys = ["incident_id", "candidate_service_id"]
    score_cols = ["p_m5e_v3", "p_m27a", "p_m27a_core", "p_m27b", "p_m27b_core"]
    for name in ("re2", "re3", "orca", "nezha", "re2_healthy", "re3_healthy", "orca_healthy"):
        sub = m27[m27["table"] == name][[*keys, *score_cols]]
        merged = tables[name].merge(sub, on=keys, how="left")
        assert len(merged) == len(tables[name]) and merged["p_m27b"].notna().all()
        tables[name] = merged

    thrs = {c: _quiet_thr(tables["re2_healthy"], c) for c in score_cols}
    print("Quiet RE2 thresholds:", thrs)

    specs = (
        ("m5e_v3_baseline", "p_m5e_v3", "p_m5e_v3", False),
        ("m28_decoupled_primary", "p_m27b", "p_m27a", False),
        ("m28_diag_core_conf", "p_m27b", "p_m27a_core", False),
        ("m28_diag_all_core", "p_m27b_core", "p_m27a_core", False),
        ("m28_diag_consensus", "p_m27b", "p_m27a", True),
    )

    out_models: dict[str, Any] = {}
    sets = ("re2", "re3", "orca", "nezha", "re2_healthy", "re3_healthy", "orca_healthy")
    for label, ocol, ccol, cons in specs:
        cases = {n: per_case(tables[n], ocol) for n in ("re2", "re3", "orca", "nezha")}
        cases["ext_pooled_538"] = pd.concat([cases["orca"], cases["nezha"]])
        gates = {
            n: _eval_decoupled_gate(
                tables[n],
                ocol,
                ccol,
                thrs[ocol],
                thrs[ccol],
                is_placebo=n.endswith("healthy"),
                require_consensus=cons,
            )
            for n in sets
        }
        out_models[label] = {
            "order_col": ocol,
            "conf_col": ccol,
            "thr_order": thrs[ocol],
            "thr_conf": thrs[ccol],
            "require_consensus": cons,
            "acc": {n: summary(c) for n, c in cases.items()},
            "gates": gates,
        }

    # Pre-committed checks for m28_decoupled_primary only
    p = out_models["m28_decoupled_primary"]
    b_lofo = float(m27_meta["models"]["m27b_drop7_rel_78f"]["re2_lofo_270"]["acc_at_1"])
    rule1 = bool(
        p["acc"]["re2"]["acc_at_1"] >= 0.9233
        and b_lofo >= 0.9344
        and p["gates"]["re2"]["acc1_when_answered"] >= 0.97
    )
    rule2 = bool(
        p["acc"]["re3"]["acc_at_1"] >= 0.8222 and p["gates"]["re3"]["acc1_when_answered"] >= 0.90
    )
    rule3 = bool(
        p["acc"]["orca"]["acc_at_1"] >= 0.4966
        and p["acc"]["nezha"]["acc_at_1"] >= 0.3267
        and p["acc"]["ext_pooled_538"]["acc_at_1"] > 0.4647
        and p["gates"]["orca"]["acc1_when_answered"] >= 0.6842
        and p["gates"]["nezha"]["acc1_when_answered"] >= 0.90
    )
    rule4 = bool(
        p["gates"]["re2_healthy"]["supported"] <= 4
        and p["gates"]["re3_healthy"]["supported"] <= 5
        and p["gates"]["orca_healthy"]["supported"] < 42
    )

    report: dict[str, Any] = {
        "experiment_id": "exp_m28_decoupled_gate_v1",
        "dataset_name": "RE2,RE3,ORCA2-TT,ORCA2-HS,ORCA2-OTEL,NEZHA-OB,NEZHA-TT",
        "incident_count": 898,
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "protocol_commit": "01af18f",
        "m27b_re2_lofo_270": b_lofo,
        "models": out_models,
        "promotion_checks_m28": {
            "rule1_re2_retention_and_prec": rule1,
            "rule2_re3_retention_and_prec": rule2,
            "rule3_external_transfer_and_prec": rule3,
            "rule4_healthy_fa_strictly_better_orca": rule4,
        },
        "promoted_m28": bool(rule1 and rule2 and rule3 and rule4),
    }
    (OUT / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    print("\n=== M28 DECOUPLED GATE SUMMARY ===")
    for label, mv in out_models.items():
        gs = mv["gates"]
        ac = mv["acc"]
        print(
            f"  {label:23s} RE2={ac['re2']['acc_at_1']:.4f} RE3={ac['re3']['acc_at_1']:.4f} "
            f"ORCA={ac['orca']['acc_at_1']:.4f} NEZHA={ac['nezha']['acc_at_1']:.4f} "
            f"EXT={ac['ext_pooled_538']['acc_at_1']:.4f}"
        )
        print(
            f"    cov/prec: RE2={gs['re2']['rate']:.3f}/{gs['re2']['acc1_when_answered']:.3f} "
            f"RE3={gs['re3']['rate']:.3f}/{gs['re3']['acc1_when_answered']:.3f} "
            f"ORCA={gs['orca']['rate']:.3f}/{gs['orca']['acc1_when_answered']:.3f} "
            f"NEZHA={gs['nezha']['rate']:.3f}/{gs['nezha']['acc1_when_answered']:.3f} | "
            f"FA=({gs['re2_healthy']['supported']},{gs['re3_healthy']['supported']},{gs['orca_healthy']['supported']})"
        )
    print("  Checks:", report["promotion_checks_m28"], "promoted=", report["promoted_m28"])


if __name__ == "__main__":
    main()
