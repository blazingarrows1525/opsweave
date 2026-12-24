"""Milestone 24: External test on Nezha (FSE 2023, MIT) using unchanged M5E v3 and upload formula.

Protocol committed in docs/experiment_reports/milestone_24_nezha_external_test.md (commit 58f4668).
No model is trained, tuned, or modified on Nezha.
"""

from __future__ import annotations

import gc
import json
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from build_m5_prod_v3_bundle import _eval_rule_a, _mask_jsd
from evaluate_openrca2_external import (
    BUNDLE,
    UPLOAD,
    fit_recipe,
    load_tables,
    paired_difference,
    per_case,
    summary,
)
from opsweave.config.settings import DetectorParams
from opsweave.evaluation.metrics import rank_candidates
from opsweave.fusion.multimodal_runner import _topology_features_for_case
from opsweave.ingestion.generic.adapter import build_signal_input_from_files
from opsweave.ingestion.nezha.converter import (
    CODE_FAULTS,
    NezhaConvertedCase,
    convert_nezha_case,
    load_construct_baseline,
    load_day_metrics,
    read_nezha_labels,
)
from opsweave.ingestion.nezha.downloader import REVISION
from opsweave.logs.analyzer import analyze_case_logs
from opsweave.metrics.detectors import analyze_case_metrics
from opsweave.preprocessing.rcaeval_metrics import _case_to_long_table
from opsweave.traces.analyzer import analyze_case_traces
from opsweave.verification.verifier import evaluate_evidence_sufficiency

RAW = Path("data/raw/nezha")
OUT = Path("experiments/evaluation/nezha_external_v1")
CURRENT = "p_current"


def _extract_features(case: NezhaConvertedCase, incident_id: str) -> pd.DataFrame:
    source = incident_id.split(":", 1)[-1]
    long_tbl, _ = _case_to_long_table(
        df=case.metrics,
        incident_id=incident_id,
        source_case_id=source,
        system_id=case.system_id,
        inject_raw=case.inject_s,
        time_unit="unix_s",
    )
    m_res = analyze_case_metrics(long_tbl.to_pandas(), incident_id, DetectorParams(), seed=42)
    cands = list(m_res.candidate_ids)
    l_res = analyze_case_logs(
        case.logs[["timestamp", "container_name", "message"]],
        incident_id=incident_id,
        system_id=case.system_id,
        inject_time_s=case.inject_s,
        source_case_id=source,
        all_candidate_service_ids=cands,
    )
    t_res = analyze_case_traces(
        case.traces,
        incident_id=incident_id,
        system_id=case.system_id,
        inject_time_s=case.inject_s,
        source_case_id=source,
        all_candidate_service_ids=cands,
    )
    merged = m_res.candidate_features.merge(
        l_res.service_features.drop(columns=["incident_id"]),
        on="candidate_service_id",
        how="outer",
    ).merge(
        t_res.service_features.drop(columns=["incident_id"]),
        on="candidate_service_id",
        how="outer",
    )
    merged["incident_id"] = incident_id
    merged["has_metrics"] = np.where(merged["n_metrics"].fillna(0.0) > 0, 1.0, 0.0)
    num_cols = [c for c in merged.columns if c not in ("incident_id", "candidate_service_id")]
    merged[num_cols] = merged[num_cols].fillna(0.0)
    topo = _topology_features_for_case(merged, t_res.observed_edges)
    return _mask_jsd(merged.merge(topo, on="candidate_service_id", how="left"), 10)


def _upload_scores(case: NezhaConvertedCase, incident_id: str) -> pd.DataFrame:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        case.metrics.to_parquet(base / "metrics.parquet", index=False)
        case.logs.rename(columns={"container_name": "service"})[
            ["timestamp", "service", "level", "message"]
        ].to_parquet(base / "logs.parquet", index=False)
        spans = case.traces
        pd.DataFrame(
            {
                "time": spans["startTime"].to_numpy(dtype="float64") / 1e6,
                "service": spans["serviceName"],
                "duration_ms": spans["duration"].to_numpy(dtype="float64") / 1e3,
            }
        ).to_parquet(base / "traces.parquet", index=False)
        sig = build_signal_input_from_files(
            incident_id=incident_id,
            metrics_path=base / "metrics.parquet",
            logs_path=base / "logs.parquet",
            traces_path=base / "traces.parquet",
            alert_time=float(case.inject_s),
            system_id=case.system_id,
        )
    ranked = pd.DataFrame(sig["ranked_candidates"])[["service_id", "score"]]
    ranked.columns = ["candidate_service_id", UPLOAD]
    ranked["upload_exceedance"] = float(sig["incident_exceedance"] or 0.0)
    return ranked


def _nezha_breakdown(cases: pd.DataFrame) -> dict[str, Any]:
    code = cases["fault"].isin(CODE_FAULTS)
    return {
        "all": summary(cases),
        "code_faults": summary(cases[code]),
        "infra_faults": summary(cases[~code]),
        "by_system": {str(k): summary(g) for k, g in cases.groupby("suite")},
        "by_fault": {str(k): summary(g) for k, g in cases.groupby("fault")},
    }


def _upload_gate_faulty(df: pd.DataFrame) -> dict[str, Any]:
    named = right = 0
    for _, g in df.groupby("incident_id", sort=True):
        names = g["candidate_service_id"].astype(str)
        ranked = rank_candidates(dict(zip(names, g[UPLOAD], strict=True)))
        present = ["metrics"] + [m for m in ("logs", "traces") if float(g[f"has_{m}"].max()) > 0]
        dec = evaluate_evidence_sufficiency(
            ranked_candidates=ranked,
            modalities_present=present,
            supporting_signal_count=len(present),
            contradiction_count=0,
            incident_exceedance=float(g["upload_exceedance"].max()),
            score_is_calibrated=False,
        )
        if dec.status == "SUPPORTED_HYPOTHESIS":
            named += 1
            right += int(ranked[0][0] == str(g["_root"].iloc[0]))
    n = int(df["incident_id"].nunique())
    return {
        "n": n,
        "supported": named,
        "rate": round(named / n, 4) if n else 0.0,
        "acc1_when_answered": round(right / named, 4) if named else None,
    }


def main() -> None:
    t0 = time.perf_counter()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    features = [str(f) for f in manifest["shared_e6_features"]]

    labels = read_nezha_labels(RAW)
    print(f"Loaded {len(labels)} Nezha fault labels", flush=True)

    feat_path = OUT / "features.parquet"
    if feat_path.exists():
        nezha = pd.read_parquet(feat_path)
    else:
        frames: list[pd.DataFrame] = []
        day_cache: dict[str, tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]] = {}
        for i, lbl in enumerate(labels, start=1):
            if lbl.day not in day_cache:
                day_cache.clear()
                gc.collect()
                dm = load_day_metrics(RAW / "rca_data" / lbl.day)
                bt, bl = load_construct_baseline(RAW, lbl.day)
                day_cache[lbl.day] = (dm, bt, bl)
                print(
                    f"  loaded day {lbl.day}: metrics={dm.shape}, "
                    f"base_traces={len(bt)}, base_logs={len(bl)}",
                    flush=True,
                )
            dm, bt, bl = day_cache[lbl.day]
            case = convert_nezha_case(
                RAW,
                day=lbl.day,
                system_id=lbl.system_id,
                inject_s=lbl.inject_s,
                prev_inject_s=lbl.prev_inject_s,
                day_metrics=dm,
                base_traces=bt,
                base_logs=bl,
            )
            inc_id = f"NEZHA-{lbl.system_id.upper()}:{lbl.case_id}"
            fr = _extract_features(case, inc_id).merge(
                _upload_scores(case, inc_id), on="candidate_service_id", how="outer"
            )
            fr["incident_id"] = inc_id
            fr[UPLOAD] = fr[UPLOAD].fillna(0.0)
            fr["upload_exceedance"] = fr["upload_exceedance"].fillna(0.0)
            fr["_label"] = (fr["candidate_service_id"] == lbl.root_service_id).astype("int64")
            fr["_root"] = lbl.root_service_id
            fr["_fault"] = lbl.fault
            fr["_suite"] = f"NEZHA-{lbl.system_id.upper()}"
            frames.append(fr)
            del case
            if i % 10 == 0 or i == len(labels):
                gc.collect()
                print(
                    f"  extracted {i}/{len(labels)} "
                    f"after {(time.perf_counter() - t0) / 60:.1f} min",
                    flush=True,
                )
        nezha = pd.concat(frames, ignore_index=True)
        nezha.to_parquet(feat_path, index=False, compression="zstd")

    for col in features:
        if col not in nezha.columns:
            nezha[col] = 0.0
    nezha[features] = nezha[features].fillna(0.0)

    # Also build the 4 split-half construct_data healthy windows (transparency only, n=4).
    healthy_frames: list[pd.DataFrame] = []
    for day, sys_id in (
        ("2022-08-22", "ob"),
        ("2022-08-23", "ob"),
        ("2023-01-29", "tt"),
        ("2023-01-30", "tt"),
    ):
        bt, bl = load_construct_baseline(RAW, day)
        dm = load_day_metrics(RAW / "rca_data" / day)
        t0_s = int(bt["startTime"].min() // 1_000_000)
        mid_s = t0_s + 30
        m_sub = dm[dm["time"] <= t0_s + 180].head(6).reset_index(drop=True)
        m_mid = int(m_sub["time"].iloc[len(m_sub) // 2]) if len(m_sub) >= 4 else mid_s
        # Use construct minute midpoint for traces/logs; metrics midpoint only if available.
        case_h = NezhaConvertedCase(
            system_id=sys_id, inject_s=mid_s, metrics=m_sub, logs=bl, traces=bt
        )
        inc_id = f"NEZHA-{sys_id.upper()}:construct_{day}"
        hf = _extract_features(case_h, inc_id).merge(
            _upload_scores(case_h, inc_id), on="candidate_service_id", how="outer"
        )
        hf["incident_id"] = inc_id
        hf[UPLOAD] = hf[UPLOAD].fillna(0.0)
        hf["upload_exceedance"] = hf["upload_exceedance"].fillna(0.0)
        hf["_label"] = 0
        hf["_suite"] = f"NEZHA-{sys_id.upper()}"
        hf["_m_mid_note"] = m_mid
        healthy_frames.append(hf)
    healthy = pd.concat(healthy_frames, ignore_index=True)
    for col in features:
        if col not in healthy.columns:
            healthy[col] = 0.0
    healthy[features] = healthy[features].fillna(0.0)

    # Score with unchanged M5E_knn_gated_oof_v3_jsd_min10
    re2 = load_tables(features)["re2"]
    scorer = fit_recipe(re2, features, stored=True)
    cols = [*features, "incident_id", "candidate_service_id", "_label"]
    combo = pd.concat([nezha[cols], healthy[cols]], ignore_index=True)
    scores = scorer(combo)
    nezha[CURRENT] = scores[: len(nezha)]
    healthy[CURRENT] = scores[len(nezha) :]

    # Verify RE3 isn't drifted? M21 already verified gap 0.0. Save exact results.
    c_cur = per_case(nezha, CURRENT)
    c_upl = per_case(nezha, UPLOAD)
    c_met = per_case(nezha, "cusum_max")

    # Healthy construct_data outcomes (n=4, explicitly too small for FA rate)
    h_cur = _eval_rule_a(
        healthy, CURRENT, float(manifest["recommended_min_top_score"]), is_placebo=True
    )
    h_upl = 0
    for _, g in healthy.groupby("incident_id", sort=True):
        names = g["candidate_service_id"].astype(str)
        ranked = rank_candidates(dict(zip(names, g[UPLOAD], strict=True)))
        present = ["metrics"] + [m for m in ("logs", "traces") if float(g[f"has_{m}"].max()) > 0]
        if (
            evaluate_evidence_sufficiency(
                ranked_candidates=ranked,
                modalities_present=present,
                supporting_signal_count=len(present),
                contradiction_count=0,
                incident_exceedance=float(g["upload_exceedance"].max()),
                score_is_calibrated=False,
            ).status
            == "SUPPORTED_HYPOTHESIS"
        ):
            h_upl += 1

    report: dict[str, Any] = {
        "experiment_id": "exp_nezha_external_v1",
        "dataset_name": "NEZHA-OB,NEZHA-TT",
        "incident_count": len(c_cur),
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "protocol_commit": "58f4668",
        "dataset": f"IntelligentDDS/Nezha@{REVISION}",
        "current_ranker": _nezha_breakdown(c_cur),
        "upload_formula": _nezha_breakdown(c_upl),
        "strongest_metric_change_only": _nezha_breakdown(c_met),
        "current_minus_upload": paired_difference(c_cur, c_upl),
        "gate_current_ranker": _eval_rule_a(
            nezha, CURRENT, float(manifest["recommended_min_top_score"]), is_placebo=False
        ),
        "gate_upload_formula": _upload_gate_faulty(nezha),
        "construct_data_healthy_n4_note": (
            "NOT_MEASURED at scale (only 4 1-minute fault-free files exist)"
        ),
        "construct_data_healthy_n4": {
            "current_ranker_supported": h_cur["supported"],
            "upload_formula_supported": h_upl,
            "n": 4,
        },
        "runtime_seconds": round(time.perf_counter() - t0, 2),
    }
    (OUT / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print("\n=== NEZHA SUMMARY ===")
    print(
        "Current ranker:",
        report["current_ranker"]["all"],
        "code:",
        report["current_ranker"]["code_faults"]["acc_at_1"],
    )
    print(
        "Upload formula:",
        report["upload_formula"]["all"],
        "code:",
        report["upload_formula"]["code_faults"]["acc_at_1"],
    )
    print(
        "By system (current):",
        {k: v["acc_at_1"] for k, v in report["current_ranker"]["by_system"].items()},
    )
    print("Current - Upload:", report["current_minus_upload"])


if __name__ == "__main__":
    main()
