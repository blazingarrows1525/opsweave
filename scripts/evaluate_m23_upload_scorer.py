"""Milestone 23: Evaluate pure-core trained upload scorer and 10-min healthy baselines.

Protocol committed in docs/experiment_reports/milestone_23_upload_ranker_and_long_baselines.md
at commit 2628ddb. Gate thresholds are strictly unchanged.
"""

from __future__ import annotations

import gc
import json
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from build_m5_prod_v3_bundle import _eval_rule_a, _mask_jsd
from evaluate_openrca2_external import (
    BUNDLE,
    CFG,
    UPLOAD,
    folds_by_group,
    load_tables,
    paired_difference,
    per_case,
    summary,
)
from opsweave.config.settings import DetectorParams
from opsweave.evaluation.no_fault import wilson_interval
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf
from opsweave.fusion.multimodal_runner import _topology_features_for_case
from opsweave.fusion.shift_gate import SchemaKnnShiftGate
from opsweave.ingestion.generic.adapter import build_signal_input_from_files
from opsweave.logs.analyzer import analyze_case_logs
from opsweave.metrics.detectors import analyze_case_metrics
from opsweave.preprocessing.rcaeval_metrics import _case_to_long_table
from opsweave.traces.analyzer import analyze_case_traces
from opsweave.verification.verifier import (
    KNN_GATED_V3_MIN_TOP_SCORE,
    QUIET_CALIBRATED_MIN_TOP_SCORE,
    evaluate_evidence_sufficiency,
)

OUT = Path("experiments/evaluation/m23_upload_scorer_v1")
RAW_SUITES = (
    ("RE2-OB", "ob", Path("data/raw/rcaeval_re2ob")),
    ("RE2-SS", "ss", Path("data/raw/rcaeval_re2ss")),
    ("RE2-TT", "tt", Path("data/raw/rcaeval_re2tt")),
    ("RE3-OB", "ob", Path("data/raw/rcaeval_re3ob")),
    ("RE3-SS", "ss", Path("data/raw/rcaeval_re3ss")),
    ("RE3-TT", "tt", Path("data/raw/rcaeval_re3tt")),
)
BASELINE_S = 600


def _core_blend(p_lgbm: np.ndarray, p_lr: np.ndarray, shifted: np.ndarray) -> np.ndarray:
    return np.asarray(np.where(shifted, p_lgbm, 0.5 * p_lgbm + 0.5 * p_lr), dtype="float64")


def _score_with_bundle(
    df: pd.DataFrame,
    features: list[str],
    trees: Any,
    linear: Any,
    gate: SchemaKnnShiftGate,
) -> np.ndarray:
    x = df[features].fillna(0.0).to_numpy(dtype="float64")
    km = gate.score_incidents(df)
    shifted = np.asarray([km[str(i)][1] for i in df["incident_id"]], dtype=bool)
    p_lgb = np.asarray(trees.predict_proba(x), dtype="float64")[:, 1]
    p_lr = np.asarray(linear.predict_proba(x), dtype="float64")[:, 1]
    return _core_blend(p_lgb, p_lr, shifted)


def _eval_upload_signal(sig: dict[str, Any]) -> bool:
    ranked = [
        (str(r["service_id"]), float(r["score"])) for r in (sig.get("ranked_candidates") or [])
    ]
    mods = list(sig.get("available_modalities") or [])
    dec = evaluate_evidence_sufficiency(
        ranked_candidates=ranked,
        modalities_present=mods,
        supporting_signal_count=len(mods),
        contradiction_count=0,
        incident_exceedance=sig.get("incident_exceedance"),
        score_is_calibrated=False,
        min_top_score=0.35,
    )
    return dec.status == "SUPPORTED_HYPOTHESIS"


def _slice_pre_injection_case(
    case_dir: Path, system_id: str, suite: str
) -> tuple[str, int, int, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    inject_s = int((case_dir / "inject_time.txt").read_text(encoding="utf-8").strip())
    m_df = pd.read_parquet(case_dir / "metrics.parquet").sort_values("time")
    m_df = m_df[m_df["time"] < inject_s].reset_index(drop=True)
    start_s = int(m_df["time"].min())
    alert_s = start_s + BASELINE_S

    logs_p = case_dir / "logs.parquet"
    if logs_p.exists():
        l_df = pd.read_parquet(logs_p, columns=["timestamp", "container_name", "message"])
        l_df = l_df[l_df["timestamp"] < inject_s].reset_index(drop=True)
    else:
        l_df = pd.DataFrame(columns=["timestamp", "container_name", "message"])

    tr_p = case_dir / "traces.parquet"
    if tr_p.exists():
        t_df = pd.read_parquet(
            tr_p,
            columns=[
                "traceID",
                "spanID",
                "serviceName",
                "parentSpanID",
                "startTime",
                "duration",
                "statusCode",
            ],
        )
        if not t_df.empty:
            s0 = int(t_df["startTime"].iloc[0])
            mult = (
                1_000_000_000
                if s0 > 10**17
                else (1_000_000 if s0 > 10**14 else (1_000 if s0 > 10**11 else 1))
            )
            t_df = t_df[t_df["startTime"] < inject_s * mult].reset_index(drop=True)
    else:
        t_df = pd.DataFrame(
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
    inc_id = f"{suite}:{case_dir.name}:healthy10m"
    return inc_id, start_s, alert_s, m_df, l_df, t_df


def _run_upload_formula_on_sliced(
    inc_id: str,
    alert_s: int,
    m_df: pd.DataFrame,
    l_df: pd.DataFrame,
    t_df: pd.DataFrame,
    system_id: str,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        m_p = base / "metrics.parquet"
        m_df.to_parquet(m_p, index=False)
        l_p: Path | None = None
        if not l_df.empty:
            l_p = base / "logs.parquet"
            l_df.rename(columns={"container_name": "service"}).to_parquet(l_p, index=False)
        t_p: Path | None = None
        if not t_df.empty:
            s0 = int(t_df["startTime"].iloc[0])
            scale_s = (
                1e-9 if s0 > 10**17 else (1e-6 if s0 > 10**14 else (1e-3 if s0 > 10**11 else 1.0))
            )
            t_p = base / "traces.parquet"
            pd.DataFrame(
                {
                    "time": t_df["startTime"].to_numpy(dtype="float64") * scale_s,
                    "service": t_df["serviceName"],
                    "duration_ms": t_df["duration"].to_numpy(dtype="float64") / 1e3,
                }
            ).to_parquet(t_p, index=False)
        return build_signal_input_from_files(
            incident_id=inc_id,
            metrics_path=m_p,
            logs_path=l_p,
            traces_path=t_p,
            alert_time=float(alert_s),
            system_id=system_id,
        )


def _extract_core_features_sliced(
    inc_id: str,
    case_name: str,
    alert_s: int,
    m_df: pd.DataFrame,
    l_df: pd.DataFrame,
    t_df: pd.DataFrame,
    system_id: str,
) -> pd.DataFrame:
    long_tbl, _ = _case_to_long_table(
        df=m_df,
        incident_id=inc_id,
        source_case_id=case_name,
        system_id=system_id,
        inject_raw=alert_s,
        time_unit="unix_s",
    )
    m_res = analyze_case_metrics(long_tbl.to_pandas(), inc_id, DetectorParams(), seed=42)
    cands = list(m_res.candidate_ids)
    l_res = analyze_case_logs(
        l_df,
        incident_id=inc_id,
        system_id=system_id,
        inject_time_s=alert_s,
        source_case_id=case_name,
        all_candidate_service_ids=cands,
    )
    t_res = analyze_case_traces(
        t_df,
        incident_id=inc_id,
        system_id=system_id,
        inject_time_s=alert_s,
        source_case_id=case_name,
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
    merged["has_metrics"] = np.where(merged["n_metrics"].fillna(0.0) > 0, 1.0, 0.0)
    num_cols = [c for c in merged.columns if c not in ("incident_id", "candidate_service_id")]
    merged[num_cols] = merged[num_cols].fillna(0.0)
    topo = _topology_features_for_case(merged, t_res.observed_edges)
    return _mask_jsd(merged.merge(topo, on="candidate_service_id", how="left"), 10)


def _rate_block(supported: int, n: int) -> dict[str, Any]:
    return {
        "n": n,
        "supported": supported,
        "rate": round(supported / n, 4) if n else 0.0,
        "ci95": wilson_interval(supported, n),
    }


def main() -> None:
    t0 = time.perf_counter()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    features = [str(f) for f in manifest["shared_e6_features"]]
    trees = joblib.load(BUNDLE / "pooled_re2_lgbm.joblib")
    linear = joblib.load(BUNDLE / "pooled_re2_platt_lr.joblib")
    gate = SchemaKnnShiftGate.from_arrays(
        manifest["schema_knn_gate"], np.load(BUNDLE / "schema_knn_ref_z.npy")
    )

    tables = load_tables(features)
    re2, re2_h = tables["re2"], tables["re2_healthy"]
    re3, re3_h = tables["re3"], tables["re3_healthy"]
    orca, orca_h = tables["orca"], tables["orca_healthy"]

    # 1. Leak-free 5-fold event-grouped OOF for m5_core_no_torch_v3 on RE2 + RE2 healthy
    re2_folds = folds_by_group(re2, re2["_group"])
    fold_models: dict[int, tuple[Any, Any, SchemaKnnShiftGate]] = {}
    re2["p_core"] = 0.0
    re2_h["p_core"] = 0.0
    f_arr = re2["incident_id"].map(re2_folds).to_numpy()
    fh_arr = re2_h["incident_id"].str.removesuffix(":placebo").map(re2_folds).to_numpy()
    for f in range(CFG.cv_folds):
        tr = re2[f_arr != f].reset_index(drop=True)
        x_tr = tr[features].to_numpy(dtype="float64")
        y_tr = tr["_label"].to_numpy(dtype="int64")
        f_lgb = _make_lgbm_clf(CFG).fit(x_tr, y_tr)
        f_lr = _fit_calibrated_lr(x_tr, y_tr, tr["_group"].to_numpy(), CFG)
        f_gate = SchemaKnnShiftGate.fit(tr, k=5, quantile=0.95)
        fold_models[f] = (f_lgb, f_lr, f_gate)
        re2.loc[f_arr == f, "p_core"] = _score_with_bundle(
            re2[f_arr == f], features, f_lgb, f_lr, f_gate
        )
        re2_h.loc[fh_arr == f, "p_core"] = _score_with_bundle(
            re2_h[fh_arr == f], features, f_lgb, f_lr, f_gate
        )

    # 2. Pooled RE2 -> RE3, RE3 healthy, OpenRCA 2.0, OpenRCA 2.0 healthy
    for tbl in (re3, re3_h, orca, orca_h):
        tbl["p_core"] = _score_with_bundle(tbl, features, trees, linear, gate)

    orca_core_cases = per_case(orca, "p_core")
    orca_upload_cases = per_case(orca, UPLOAD)
    orca_diff = paired_difference(orca_core_cases, orca_upload_cases)
    re2_core_cases = per_case(re2, "p_core")
    re3_core_cases = per_case(re3, "p_core")

    gates_core = {
        name: _eval_rule_a(
            tbl, "p_core", KNN_GATED_V3_MIN_TOP_SCORE, is_placebo=name.endswith("healthy")
        )
        for name, tbl in (
            ("re2", re2),
            ("re3", re3),
            ("orca", orca),
            ("re2_healthy", re2_h),
            ("re3_healthy", re3_h),
            ("orca_healthy", orca_h),
        )
    }

    # 3. Real healthy recordings with exact 10-minute (600 s) baselines
    formula_all_fa = 0
    formula_all_n = 0
    formula_by_suite: dict[str, dict[str, int]] = {}
    paired_formula_fa = 0
    paired_core_fa = 0
    paired_core_stored_fa = 0
    paired_n = 0
    paired_by_suite: dict[str, dict[str, int]] = {}
    core_runtimes_s: list[float] = []

    for suite, sys_id, raw_dir in RAW_SUITES:
        case_dirs = sorted(
            p for p in raw_dir.iterdir() if p.is_dir() and p.name.startswith(("re2", "re3"))
        )
        s_stats = {"n": 0, "fa": 0}
        p_stats = {"n": 0, "formula_fa": 0, "core_oof_fa": 0, "core_stored_fa": 0}
        for idx, cdir in enumerate(case_dirs):
            inc_id, _start_s, alert_s, m_df, l_df, t_df = _slice_pre_injection_case(
                cdir, sys_id, suite
            )
            if alert_s >= int(m_df["time"].max()) - 10:
                continue
            sig = _run_upload_formula_on_sliced(inc_id, alert_s, m_df, l_df, t_df, sys_id)
            f_hit = _eval_upload_signal(sig)
            formula_all_n += 1
            formula_all_fa += int(f_hit)
            s_stats["n"] += 1
            s_stats["fa"] += int(f_hit)

            if idx < 10:
                ts = time.perf_counter()
                feat = _extract_core_features_sliced(
                    inc_id, cdir.name, alert_s, m_df, l_df, t_df, sys_id
                )
                for col in features:
                    if col not in feat.columns:
                        feat[col] = 0.0
                feat[features] = feat[features].fillna(0.0)
                if suite.startswith("RE2"):
                    orig_inc = f"{suite}:{cdir.name}"
                    f_lgb, f_lr, f_gate = fold_models[re2_folds[orig_inc]]
                    feat["p_core_oof"] = _score_with_bundle(feat, features, f_lgb, f_lr, f_gate)
                else:
                    feat["p_core_oof"] = _score_with_bundle(feat, features, trees, linear, gate)
                feat["p_core_stored"] = _score_with_bundle(feat, features, trees, linear, gate)
                core_runtimes_s.append(time.perf_counter() - ts)

                c_oof_hit = (
                    _eval_rule_a(feat, "p_core_oof", KNN_GATED_V3_MIN_TOP_SCORE, is_placebo=True)[
                        "supported"
                    ]
                    > 0
                )
                c_st_hit = (
                    _eval_rule_a(
                        feat, "p_core_stored", KNN_GATED_V3_MIN_TOP_SCORE, is_placebo=True
                    )["supported"]
                    > 0
                )
                paired_n += 1
                paired_formula_fa += int(f_hit)
                paired_core_fa += int(c_oof_hit)
                paired_core_stored_fa += int(c_st_hit)
                p_stats["n"] += 1
                p_stats["formula_fa"] += int(f_hit)
                p_stats["core_oof_fa"] += int(c_oof_hit)
                p_stats["core_stored_fa"] += int(c_st_hit)

            del m_df, l_df, t_df
            if (idx + 1) % 30 == 0:
                gc.collect()
                print(f"  {suite}: {idx + 1}/{len(case_dirs)} done", flush=True)
        formula_by_suite[suite] = s_stats
        paired_by_suite[suite] = p_stats
        print(f"finished {suite}: formula={s_stats}, paired={p_stats}", flush=True)

    # 4. Tiny sanity check on examples/quickstart_incident
    q_dir = Path("examples/quickstart_incident")
    q_sig = build_signal_input_from_files(
        incident_id="DEMO:payment-cpu-001",
        metrics_path=q_dir / "metrics.csv",
        logs_path=q_dir / "logs.jsonl",
        traces_path=q_dir / "traces.csv",
        alert_time=1730000240.0,
        system_id="shop",
    )
    q_top = q_sig["ranked_candidates"][0] if q_sig["ranked_candidates"] else None

    # Pre-committed adoption checks (protocol commit 2628ddb)
    rule1 = bool(orca_diff["ci95"][0] > 0)
    rule2 = bool(
        paired_core_fa < paired_formula_fa
        and (paired_core_fa / paired_n) <= 0.10
        and gates_core["orca_healthy"]["rate"] <= 0.15
    )
    rule3 = bool(
        summary(re2_core_cases)["acc_at_1"] >= 0.85
        and summary(re3_core_cases)["acc_at_1"] >= 0.75
        and gates_core["re2_healthy"]["rate"] <= 0.06
        and gates_core["re3_healthy"]["rate"] <= 0.06
    )

    report: dict[str, Any] = {
        "experiment_id": "exp_m23_upload_scorer_v1",
        "dataset_name": "RE2,RE3,ORCA2-TT,ORCA2-HS,ORCA2-OTEL",
        "incident_count": int(len(re2_core_cases) + len(re3_core_cases) + len(orca_core_cases)),
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "protocol_commit": "2628ddb",
        "thresholds_unchanged": {
            "min_top_score_core": KNN_GATED_V3_MIN_TOP_SCORE,
            "min_top_score_formula": 0.35,
            "quiet_calibrated_min_top_score": QUIET_CALIBRATED_MIN_TOP_SCORE,
        },
        "external_openrca2": {
            "m5_core_no_torch_v3": summary(orca_core_cases),
            "generic_unsupervised_multimodal_v1": summary(orca_upload_cases),
            "core_minus_formula": orca_diff,
        },
        "rcaeval": {
            "re2_oof_270": summary(re2_core_cases),
            "re3_zs_90": summary(re3_core_cases),
        },
        "gates_m5_core_no_torch_v3": gates_core,
        "healthy_10min_baseline": {
            "baseline_seconds": BASELINE_S,
            "formula_all_360": _rate_block(formula_all_fa, formula_all_n),
            "formula_all_by_suite": formula_by_suite,
            "paired_60_formula": _rate_block(paired_formula_fa, paired_n),
            "paired_60_core_oof": _rate_block(paired_core_fa, paired_n),
            "paired_60_core_stored": _rate_block(paired_core_stored_fa, paired_n),
            "paired_60_by_suite": paired_by_suite,
            "core_extraction_seconds_median": round(float(np.median(core_runtimes_s)), 3),
            "core_extraction_seconds_max": round(float(np.max(core_runtimes_s)), 3),
        },
        "quickstart_formula_top": q_top,
        "adoption_checks": {
            "rule1_openrca2_beats_formula": rule1,
            "rule2_healthy_10m_and_orca_fa": rule2,
            "rule3_rcaeval_sanity": rule3,
        },
        "adopted": bool(rule1 and rule2 and rule3),
        "runtime_seconds": round(time.perf_counter() - t0, 2),
    }
    (OUT / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print("\n=== M23 SUMMARY ===")
    print(
        "ORCA2 Acc@1:",
        report["external_openrca2"]["generic_unsupervised_multimodal_v1"]["acc_at_1"],
        "->",
        report["external_openrca2"]["m5_core_no_torch_v3"]["acc_at_1"],
        orca_diff,
    )
    print("10m formula all:", report["healthy_10min_baseline"]["formula_all_360"])
    print(
        "10m paired 60 formula:",
        report["healthy_10min_baseline"]["paired_60_formula"],
        "core_oof:",
        report["healthy_10min_baseline"]["paired_60_core_oof"],
    )
    print(
        "Gates:", {k: gates_core[k]["rate"] for k in ("re2_healthy", "re3_healthy", "orca_healthy")}
    )
    print("Adoption:", report["adoption_checks"], "adopted=", report["adopted"])


if __name__ == "__main__":
    main()
