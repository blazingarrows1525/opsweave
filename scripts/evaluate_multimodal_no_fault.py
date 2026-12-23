"""E12-offline-multimodal: replay fault-free RE2/RE3 metrics, logs (Drain3), and traces.

For every case in RE2-{OB,SS,TT} and RE3-{OB,SS,TT}, takes ONLY the pre-injection healthy
window (t < inject_time_s), splits it in half at ``mid_ts``, extracts the exact E6 feature
schema via OpsWeave's production analyzers, and scores both the unsupervised multimodal blend
and the trained pooled RE2 rankers (E6_lgbm, E6_platt_lr) through the sufficiency gate.

Writes incremental JSON checkpoints after each suite so partial progress is preserved.
Raw/derived parquet rows stay gitignored under experiments/**/*.parquet.
"""

from __future__ import annotations

import argparse
import gc
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from opsweave.config.settings import DetectorParams
from opsweave.evaluation.no_fault import wilson_interval
from opsweave.fusion.multimodal_runner import _topology_features_for_case
from opsweave.ingestion.rcaeval.validator import split_metric_column
from opsweave.logs.analyzer import analyze_case_logs
from opsweave.metrics.detectors import analyze_case_metrics
from opsweave.preprocessing.rcaeval_metrics import _case_to_long_table
from opsweave.traces.analyzer import analyze_case_traces
from opsweave.verification.verifier import (
    HEALTHY_EXCEEDANCE_THRESHOLD,
    evaluate_evidence_sufficiency,
)

SUITE_SPECS: dict[str, tuple[str, str]] = {
    "re3ob": ("RE3-OB", "ob"),
    "re3ss": ("RE3-SS", "ss"),
    "re3tt": ("RE3-TT", "tt"),
    "re2ob": ("RE2-OB", "ob"),
    "re2ss": ("RE2-SS", "ss"),
    "re2tt": ("RE2-TT", "tt"),
}
DEFAULT_ORDER = ("re3ob", "re3ss", "re3tt", "re2ob", "re2ss", "re2tt")
BUNDLE_DIR = Path("artifacts/m5_prod_v1")
OUT_DIR = Path("experiments/evaluation/e12_offline_multimodal_no_fault_v1")


def _extract_case_placebo(
    case_dir: Path,
    *,
    dataset: str,
    system_id: str,
    params: DetectorParams,
    seed: int = 42,
    use_drain3: bool = True,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    case_id = case_dir.name
    inc_id = f"{dataset}:{case_id}:placebo"
    inject = int((case_dir / "inject_time.txt").read_text(encoding="utf-8").strip())

    m_wide = pd.read_parquet(case_dir / "metrics.parquet").sort_values("time")
    for col in m_wide.columns:
        if col != "time":
            split_metric_column(str(col))
    m_norm = m_wide[m_wide["time"] < inject].copy()
    t_start = int(m_norm["time"].min())
    mid = t_start + (inject - t_start) // 2

    long_tbl, _ = _case_to_long_table(
        df=m_norm,
        incident_id=inc_id,
        source_case_id=case_id,
        system_id=system_id,
        inject_raw=mid,
        time_unit="unix_s",
    )
    m_res = analyze_case_metrics(long_tbl.to_pandas(), inc_id, params, seed=seed)
    cands = list(m_res.candidate_ids)

    logs_path = case_dir / "logs.parquet"
    n_logs = 0
    if logs_path.exists():
        l_df = pd.read_parquet(logs_path)
        l_norm = l_df[l_df["timestamp"] < inject].copy()
        n_logs = len(l_norm)
        del l_df
    else:
        l_norm = pd.DataFrame(columns=["timestamp", "container_name", "message"])
    l_res = analyze_case_logs(
        l_norm,
        incident_id=inc_id,
        system_id=system_id,
        inject_time_s=mid,
        all_candidate_service_ids=cands,
        use_drain3=use_drain3,
    )

    traces_path = case_dir / "traces.parquet"
    n_spans = 0
    if traces_path.exists():
        t_df = pd.read_parquet(traces_path)
        if not t_df.empty:
            sample_ts = int(t_df["startTime"].iloc[0])
            scale = (
                1_000_000_000
                if sample_ts > 10**17
                else (1_000_000 if sample_ts > 10**14 else (1_000 if sample_ts > 10**11 else 1))
            )
            t_norm = t_df[t_df["startTime"] < inject * scale].copy()
            n_spans = len(t_norm)
        else:
            t_norm = t_df
        del t_df
    else:
        t_norm = pd.DataFrame(
            columns=[
                "traceID",
                "spanID",
                "serviceName",
                "parentSpanID",
                "startTime",
                "duration",
                "statusCode",
            ]
        )
    t_res = analyze_case_traces(
        t_norm,
        incident_id=inc_id,
        system_id=system_id,
        inject_time_s=mid,
        source_case_id=case_id,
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
    merged["incident_id"] = inc_id
    merged["dataset"] = dataset
    merged["system_id"] = system_id
    merged["has_metrics"] = np.where(merged["n_metrics"].fillna(0.0) > 0, 1.0, 0.0)
    for col in merged.columns:
        if col not in ("incident_id", "candidate_service_id", "dataset", "system_id"):
            merged[col] = merged[col].fillna(0.0)
    topo = _topology_features_for_case(merged, t_res.observed_edges)
    merged = merged.merge(topo, on="candidate_service_id", how="left")

    mods = ["metrics"]
    if n_logs > 0:
        mods.append("logs")
    if n_spans > 0:
        mods.append("traces")

    meta = {
        "incident_id": inc_id,
        "dataset": dataset,
        "modalities": mods,
        "n_logs": n_logs,
        "n_spans": n_spans,
        "n_edges": len(t_res.observed_edges),
        "pre_window_s": int(inject - t_start),
        "half_window_s": int(mid - t_start),
        "prompt_injection_hits": l_res.prompt_injection_hits,
    }
    del m_wide, m_norm, long_tbl, l_norm, t_norm, m_res, l_res, t_res
    gc.collect()
    return merged, meta


def _score_case_gate(
    ranked: list[tuple[str, float]],
    *,
    mods: list[str],
    exceedance: float,
    calibrated: bool,
    apply_healthy_gate: bool,
) -> str:
    dec = evaluate_evidence_sufficiency(
        ranked_candidates=ranked,
        modalities_present=mods,
        supporting_signal_count=len(mods),
        contradiction_count=0,
        incident_exceedance=exceedance if apply_healthy_gate else None,
        score_is_calibrated=calibrated,
    )
    return str(dec.status)


def _summarise_decisions(outcomes: list[dict[str, Any]], key: str) -> dict[str, Any]:
    n = len(outcomes)
    counts: dict[str, int] = {}
    for o in outcomes:
        st = str(o[key])
        counts[st] = counts.get(st, 0) + 1
    sup = counts.get("SUPPORTED_HYPOTHESIS", 0)
    return {
        "n": n,
        "supported_hypothesis_false_alarms": sup,
        "false_alarm_rate": round(sup / n, 4) if n else None,
        "ci95": wilson_interval(sup, n),
        "status_counts": dict(sorted(counts.items())),
    }


def _evaluate_suite_outcomes(
    feat_df: pd.DataFrame,
    case_metas: list[dict[str, Any]],
    *,
    shared_cols: list[str],
    lgb_model: Any,
    plr_model: Any,
) -> list[dict[str, Any]]:
    meta_by_id = {m["incident_id"]: m for m in case_metas}
    x_mat = feat_df.reindex(columns=shared_cols, fill_value=0.0).to_numpy(dtype="float64")
    p_lgb = lgb_model.predict_proba(x_mat)[:, 1]
    p_plr = plr_model.predict_proba(x_mat)[:, 1]
    scored = feat_df.copy()
    scored["_p_lgb"] = p_lgb
    scored["_p_plr"] = p_plr

    outcomes: list[dict[str, Any]] = []
    for inc_id, g in scored.groupby("incident_id", sort=True):
        m = meta_by_id[str(inc_id)]
        mods = list(m["modalities"])
        exc = float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else 0.0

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
        blend = 0.50 * (g["cusum_max"] / cmax) + 0.25 * l_term + 0.25 * t_term
        svcs = g["candidate_service_id"].astype(str).tolist()
        r_blend = sorted(zip(svcs, blend.tolist(), strict=True), key=lambda x: (-x[1], x[0]))
        r_lgb = sorted(zip(svcs, g["_p_lgb"].tolist(), strict=True), key=lambda x: (-x[1], x[0]))
        r_plr = sorted(zip(svcs, g["_p_plr"].tolist(), strict=True), key=lambda x: (-x[1], x[0]))

        outcomes.append(
            {
                "incident_id": str(inc_id),
                "dataset": m["dataset"],
                "modalities": mods,
                "faulty_tp_rate_max": round(exc, 6),
                "exceeds_healthy_thr": bool(exc > HEALTHY_EXCEEDANCE_THRESHOLD),
                "log_jsd_max": round(float(g["log_template_jsd"].max()), 4),
                "log_err_delta_max": round(float(g["log_err_rate_delta"].max()), 4),
                "trace_self_p95_lr_max": round(float(g["trace_self_p95_log_ratio"].max()), 4),
                "top_p_lgb": round(float(r_lgb[0][1]), 5),
                "top_p_plr": round(float(r_plr[0][1]), 5),
                "top_blend": round(float(r_blend[0][1]), 5),
                "blend_before_gate": _score_case_gate(
                    r_blend, mods=mods, exceedance=exc, calibrated=False, apply_healthy_gate=False
                ),
                "blend_after_gate": _score_case_gate(
                    r_blend, mods=mods, exceedance=exc, calibrated=False, apply_healthy_gate=True
                ),
                "lgbm_before_gate": _score_case_gate(
                    r_lgb, mods=mods, exceedance=exc, calibrated=True, apply_healthy_gate=False
                ),
                "lgbm_after_gate": _score_case_gate(
                    r_lgb, mods=mods, exceedance=exc, calibrated=True, apply_healthy_gate=True
                ),
                "platt_lr_before_gate": _score_case_gate(
                    r_plr, mods=mods, exceedance=exc, calibrated=True, apply_healthy_gate=False
                ),
                "platt_lr_after_gate": _score_case_gate(
                    r_plr, mods=mods, exceedance=exc, calibrated=True, apply_healthy_gate=True
                ),
                "n_logs": m["n_logs"],
                "n_spans": m["n_spans"],
            }
        )
    return outcomes


def _build_report(
    all_outcomes: list[dict[str, Any]],
    *,
    suites_done: list[str],
    t0: float,
    total_logs: int,
    total_spans: int,
) -> dict[str, Any]:
    policies = (
        "blend_before_gate",
        "blend_after_gate",
        "lgbm_before_gate",
        "lgbm_after_gate",
        "platt_lr_before_gate",
        "platt_lr_after_gate",
    )

    def _agg(rows: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "n_cases": len(rows),
            "exceeds_healthy_thr_count": sum(1 for r in rows if r["exceeds_healthy_thr"]),
            "exceeds_healthy_thr_rate": (
                round(sum(1 for r in rows if r["exceeds_healthy_thr"]) / len(rows), 4)
                if rows
                else None
            ),
            "policies": {p: _summarise_decisions(rows, p) for p in policies},
            "quantiles": {
                k: {
                    str(q): round(float(np.quantile([r[k] for r in rows], q)), 4)
                    for q in (0.5, 0.9, 0.95, 0.99)
                }
                for k in (
                    "faulty_tp_rate_max",
                    "log_jsd_max",
                    "trace_self_p95_lr_max",
                    "top_p_lgb",
                    "top_p_plr",
                )
            }
            if rows
            else {},
        }

    re3_rows = [r for r in all_outcomes if str(r["dataset"]).startswith("RE3")]
    re2_rows = [r for r in all_outcomes if str(r["dataset"]).startswith("RE2")]
    by_suite = {
        ds: _agg([r for r in all_outcomes if r["dataset"] == ds])
        for ds in sorted({str(r["dataset"]) for r in all_outcomes})
    }
    return {
        "experiment_id": "exp_e12_offline_multimodal_no_fault_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "source_revision": "phamquiluan/RCAEval@8b6c06a7a15bcecdbf70b611a13b789c5925dc17",
        "dataset_name": ",".join(suites_done),
        "suites_completed": suites_done,
        "incident_count": len(all_outcomes),
        "healthy_exceedance_threshold": HEALTHY_EXCEEDANCE_THRESHOLD,
        "total_placebo_logs": total_logs,
        "total_placebo_spans": total_spans,
        "design": (
            "Matched fault-free multimodal placebo replay. Takes ONLY pre-injection healthy "
            "telemetry (t < inject_time_s) from RE2 and RE3, splits in half at mid_ts, runs "
            "production metrics + Drain3 logs + traces + topology analyzers, and scores both "
            "the unsupervised multimodal blend and pooled RE2 rankers (E6_lgbm, E6_platt_lr). "
            "RE3 (n=90) is strictly zero-shot held-out from pooled RE2 training."
        ),
        "overall": _agg(all_outcomes),
        "re3_zero_shot_held_out": _agg(re3_rows),
        "re2_in_domain_systems": _agg(re2_rows),
        "by_suite": by_suite,
        "limitations": [
            "RE2 rankers were trained on RE2 faulty windows (different time slices, same systems); "
            "RE3 (n=90) is the strictly unseen zero-shot benchmark.",
            "Offline replay of pre-injection benchmark windows (360-450 s halves), not live E12.",
            "M5B-Listwise neural probabilities are not replayed here; E6_lgbm and E6_platt_lr "
            "represent the classical calibrated rankers in artifacts/m5_prod_v1/.",
        ],
        "runtime_seconds": round(time.perf_counter() - t0, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suites", nargs="+", default=list(DEFAULT_ORDER))
    parser.add_argument("--max-cases", type=int, default=None)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    t0 = time.perf_counter()
    params = DetectorParams()
    manifest = json.loads((BUNDLE_DIR / "manifest.json").read_text(encoding="utf-8"))
    shared_cols = list(manifest["shared_e6_features"])
    lgb_model = joblib.load(BUNDLE_DIR / "pooled_re2_lgbm.joblib")
    plr_model = joblib.load(BUNDLE_DIR / "pooled_re2_platt_lr.joblib")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    all_frames: list[pd.DataFrame] = []
    all_outcomes: list[dict[str, Any]] = []
    suites_done: list[str] = []
    total_logs = 0
    total_spans = 0

    for suite in args.suites:
        dataset, sys_id = SUITE_SPECS[suite]
        raw_dir = Path("data/raw") / f"rcaeval_{suite}"
        case_dirs = sorted(
            p for p in raw_dir.iterdir() if p.is_dir() and not p.name.startswith(".")
        )
        if args.max_cases is not None:
            case_dirs = case_dirs[: args.max_cases]

        st0 = time.perf_counter()
        s_frames: list[pd.DataFrame] = []
        s_metas: list[dict[str, Any]] = []
        for idx, cd in enumerate(case_dirs, start=1):
            fdf, meta = _extract_case_placebo(
                cd, dataset=dataset, system_id=sys_id, params=params, use_drain3=True
            )
            s_frames.append(fdf)
            s_metas.append(meta)
            total_logs += int(meta["n_logs"])
            total_spans += int(meta["n_spans"])
            if idx % 10 == 0 or idx == len(case_dirs):
                print(
                    f"[{dataset}] {idx}/{len(case_dirs)} elapsed={time.perf_counter() - st0:.1f}s",
                    flush=True,
                )

        suite_df = pd.concat(s_frames, ignore_index=True)
        outcomes = _evaluate_suite_outcomes(
            suite_df,
            s_metas,
            shared_cols=shared_cols,
            lgb_model=lgb_model,
            plr_model=plr_model,
        )
        all_frames.append(suite_df)
        all_outcomes.extend(outcomes)
        suites_done.append(dataset)

        report = _build_report(
            all_outcomes,
            suites_done=suites_done,
            t0=t0,
            total_logs=total_logs,
            total_spans=total_spans,
        )
        (args.out_dir / "results.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        pd.concat(all_frames, ignore_index=True).to_parquet(
            args.out_dir / "placebo_features.parquet", index=False, compression="zstd"
        )
        pol = report["by_suite"][dataset]["policies"]
        print(
            f"[{dataset}] DONE in {time.perf_counter() - st0:.1f}s -> checkpoint "
            f"(blend_after={pol['blend_after_gate']['false_alarm_rate']}, "
            f"lgbm_after={pol['lgbm_after_gate']['false_alarm_rate']}, "
            f"plr_after={pol['platt_lr_after_gate']['false_alarm_rate']})",
            flush=True,
        )


if __name__ == "__main__":
    main()
