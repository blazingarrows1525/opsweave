"""M35: Zero-leakage empirical calibration of opsweave diff, verify, and symptom memory.

Calibrates unit-matched regression thresholds STRICTLY on RE2 healthy windows (n=270) and
evaluates on held-out RE3 (90 healthy + 90 fault), OpenRCA 2.0 (437 healthy + 437 fault),
and Nezha (101 fault).

Note on units: RCAEval/ORCA2/Nezha feature parquets store ``log_err_rate_delta`` as
errors-per-second (unbounded), whereas ``opsweave diff`` computes fractional error-rate delta
in [-1, 1]. Therefore ``log_err_delta_threshold`` is NOT fitted from the parquet and is
explicitly recorded as NOT_CALIBRATED_UNIT_MISMATCH in results.json.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from opsweave.common.silence import detect_hard_silent_service
from opsweave.diff.engine import DiffReport, MetricDelta, ServiceDiffFacts
from opsweave.memory.store import find_similar_incidents, save_memory_record, symptoms_from_diff
from opsweave.verify.checker import verify_draft_against_diff

OUT_DIR = Path("experiments/evaluation/m35_evidence_gate_calibration_v1")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _conformal_q(values: list[float], alpha: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    k = min(n, max(1, math.ceil((n + 1) * (1.0 - alpha))))
    return float(s[k - 1])


def _wilson(k: int, n: int) -> tuple[float, list[float]]:
    if n == 0:
        return 0.0, [0.0, 0.0]
    p = k / n
    z = 1.959963984540054
    d = 1.0 + z * z / n
    c = (p + z * z / (2.0 * n)) / d
    h = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / d
    return round(p, 4), [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def _load_rcaeval_faults() -> pd.DataFrame:
    frames = []
    for p in (
        "experiments/fusion/re2ob_full_v1/multimodal_features.parquet",
        "experiments/fusion/re2ss_full_v1/multimodal_features.parquet",
        "experiments/fusion/re2tt_full_v1/multimodal_features.parquet",
        "experiments/fusion/re3ob_v1/multimodal_features.parquet",
        "experiments/fusion/re3ss_v1/multimodal_features.parquet",
        "experiments/fusion/re3tt_v1/multimodal_features.parquet",
    ):
        df = pd.read_parquet(p)
        raw_s = Path(p).parent.name.split("_", 1)[0].upper()
        suite = f"{raw_s[:3]}-{raw_s[3:]}"
        df["_suite_grp"] = "RE2" if suite.startswith("RE2") else "RE3"
        df["_suite_name"] = suite
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def _incident_max_stats(df: pd.DataFrame, *, min_docs: int = 30) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for inc_id, g in df.groupby("incident_id", sort=True):
        exc = float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else 0.0
        # Filter JSD to active log services so tiny-count drift does not dominate calibration
        lg = g
        if "log_norm_count" in g.columns and "log_fault_count" in g.columns:
            lg = g[(g["log_norm_count"] >= min_docs) & (g["log_fault_count"] >= min_docs)]
        jsd = (
            float(lg["log_template_jsd"].max())
            if (not lg.empty and "log_template_jsd" in lg.columns)
            else 0.0
        )
        # Filter trace ratios to active trace services
        tg = g
        if "trace_norm_spans" in g.columns and "trace_fault_spans" in g.columns:
            tg = g[(g["trace_norm_spans"] >= min_docs) & (g["trace_fault_spans"] >= min_docs)]
        tr_lr = (
            float(tg["trace_p95_log_ratio"].max())
            if (not tg.empty and "trace_p95_log_ratio" in tg.columns)
            else 0.0
        )
        tr_err = (
            float(tg["trace_error_rate_delta"].max())
            if (not tg.empty and "trace_error_rate_delta" in tg.columns)
            else 0.0
        )
        tr_ratio = math.exp(min(max(tr_lr, -10.0), 10.0))
        svcs = g["candidate_service_id"].astype(str).tolist()
        hard_silent = None
        if "trace_norm_spans" in g.columns and "trace_fault_spans" in g.columns:
            hard_silent = detect_hard_silent_service(
                svcs,
                g["trace_norm_spans"].to_numpy(dtype="float64"),
                g["trace_fault_spans"].to_numpy(dtype="float64"),
            )
        rows.append(
            {
                "incident_id": str(inc_id),
                "max_exc": exc,
                "max_jsd": jsd,
                "max_tr_ratio": tr_ratio,
                "max_tr_err": tr_err,
                "hard_silent": hard_silent,
                "suite_grp": (
                    "RE2"
                    if str(inc_id).startswith("RE2")
                    else ("RE3" if str(inc_id).startswith("RE3") else "EXT")
                ),
                "fault": str(g["_fault"].iloc[0]) if "_fault" in g.columns else "",
            }
        )
    return pd.DataFrame(rows)


def _eval_gate(
    stats: pd.DataFrame,
    *,
    exc_thr: float,
    jsd_thr: float,
    tr_ratio_thr: float,
    tr_err_thr: float,
    use_silence: bool,
    min_signals: int = 1,
) -> dict[str, Any]:
    hits = 0
    by_sig: Counter[str] = Counter()
    for row in stats.itertuples(index=False):
        fired: list[str] = []
        if row.max_exc > exc_thr:
            fired.append("metric_exc")
        if row.max_jsd >= jsd_thr:
            fired.append("log_jsd")
        if row.max_tr_ratio >= tr_ratio_thr:
            fired.append("trace_p95")
        if row.max_tr_err >= tr_err_thr:
            fired.append("trace_err")
        if use_silence and isinstance(row.hard_silent, str) and len(row.hard_silent) > 0:
            fired.append("hard_silence")
        is_hit = (len(fired) >= min_signals) or (
            use_silence and "hard_silence" in fired and min_signals <= 2
        )
        if is_hit:
            hits += 1
            for s in fired:
                by_sig[s] += 1
    rate, ci = _wilson(hits, len(stats))
    return {
        "n": len(stats),
        "fired": int(hits),
        "rate": rate,
        "ci95": ci,
        "by_signal": dict(by_sig),
    }


def _build_diff_from_group(inc_id: str, g: pd.DataFrame, thr: dict[str, float]) -> DiffReport:
    svcs = g["candidate_service_id"].astype(str).tolist()
    hard_silent = None
    if "trace_norm_spans" in g.columns and "trace_fault_spans" in g.columns:
        hard_silent = detect_hard_silent_service(
            svcs,
            g["trace_norm_spans"].to_numpy(dtype="float64"),
            g["trace_fault_spans"].to_numpy(dtype="float64"),
        )
    has_l = bool("has_logs" in g.columns and float(g["has_logs"].max()) > 0)
    has_t = bool("has_traces" in g.columns and float(g["has_traces"].max()) > 0)
    mods = ["metrics"] + (["logs"] if has_l else []) + (["traces"] if has_t else [])
    svc_facts: list[ServiceDiffFacts] = []
    for row in g.itertuples(index=False):
        rdict = row._asdict()
        tr_lr = float(rdict.get("trace_p95_log_ratio", 0.0) or 0.0)
        tr_ratio = math.exp(min(max(tr_lr, -5.0), 5.0)) if has_t else None
        exc = float(rdict.get("faulty_tp_rate", 0.0) or 0.0)
        jsd = float(rdict.get("log_template_jsd", 0.0) or 0.0)
        tr_err = float(rdict.get("trace_error_rate_delta", 0.0) or 0.0)
        n_sp = int(rdict.get("trace_norm_spans", 0) or 0)
        f_sp = int(rdict.get("trace_fault_spans", 0) or 0)
        n_lg = int(rdict.get("log_norm_count", 0) or 0)
        f_lg = int(rdict.get("log_fault_count", 0) or 0)
        svc_id = str(rdict["candidate_service_id"])
        is_hs = hard_silent == svc_id
        reasons = []
        if exc > thr["exc"]:
            reasons.append("metric_exc")
        if jsd >= thr["jsd"] and n_lg >= 30 and f_lg >= 30:
            reasons.append("log_jsd")
        if tr_ratio is not None and tr_ratio >= thr["tr_ratio"] and n_sp >= 30 and f_sp >= 30:
            reasons.append("trace_p95")
        if tr_err >= thr["tr_err"] and n_sp >= 30 and f_sp >= 30:
            reasons.append("trace_err")
        if is_hs:
            reasons.append("hard_silent")
        svc_facts.append(
            ServiceDiffFacts(
                service=svc_id,
                score=round(float(rdict.get("cusum_max", 0.0) or 0.0), 4),
                regressed=bool(reasons),
                reasons=reasons,
                metric_cusum_max=float(rdict.get("cusum_max", 0.0) or 0.0),
                metric_exceedance_rate=exc,
                metric_max_robust_z=float(rdict.get("robust_z_max", 0.0) or 0.0),
                log_before_count=n_lg,
                log_after_count=f_lg,
                log_err_delta=0.0,  # unit mismatch in parquet (err/s vs fraction)
                log_template_jsd=jsd,
                log_unseen_ratio=float(rdict.get("log_unseen_template_ratio", 0.0) or 0.0),
                trace_before_count=n_sp,
                trace_after_count=f_sp,
                trace_p95_ratio=round(tr_ratio, 4) if tr_ratio is not None else None,
                trace_err_delta=tr_err,
                trace_peer_drop_frac=1.0 if is_hs else 0.0,
                hard_silent=is_hs,
                metrics=[
                    MetricDelta(
                        service=svc_id,
                        metric=col.replace("rz_", ""),
                        before_median=1.0,
                        after_median=1.0,
                        delta=0.0,
                        exceedance_rate=exc,
                        cusum_peak=float(rdict.get("cusum_max", 0.0) or 0.0),
                        ewma_peak=0.0,
                        max_robust_z=float(rdict.get(col, 0.0) or 0.0),
                        before_points=10,
                        after_points=10,
                    )
                    for col in (
                        "rz_cpu",
                        "rz_mem",
                        "rz_load",
                        "rz_latency",
                        "rz_error",
                        "rz_workload",
                    )
                    if float(rdict.get(col, 0.0) or 0.0) >= 2.5
                ],
            )
        )
    svc_facts.sort(key=lambda s: (-int(s.regressed), -int(s.hard_silent), -s.score, s.service))
    reg = [s for s in svc_facts if s.regressed]
    return DiffReport(
        system_id="eval",
        verdict="REGRESS" if reg else "PASS",
        exit_code=1 if reg else 0,
        modalities_present=mods,
        baseline_duration_s=600.0,
        top_service=svc_facts[0].service if svc_facts else None,
        hard_silent_service=hard_silent,
        services=svc_facts,
    )


def _eval_memory(
    re2: pd.DataFrame,
    re3: pd.DataFrame,
    orca: pd.DataFrame,
    nezha: pd.DataFrame,
    thr: dict[str, float],
) -> dict[str, Any]:
    import tempfile

    def _index_df(df: pd.DataFrame, store: Path) -> list[tuple[str, str, list[str]]]:
        items = []
        for inc_id, g in df.groupby("incident_id", sort=True):
            fault = str(g["_fault"].iloc[0]).lower() if "_fault" in g.columns else ""
            if not fault:
                continue
            rep = _build_diff_from_group(str(inc_id), g, thr)
            syms = symptoms_from_diff(rep)
            save_memory_record(
                store,
                incident_id=str(inc_id),
                symptoms=syms,
                summary=fault,
                fault_label=fault,
            )
            items.append((str(inc_id), fault, syms))
        return items

    # RE2 -> RE3 exact same-fault retrieval
    out: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "re2"
        re2_items = _index_df(re2, store)
        re2_fault_counts = Counter(f for _, f, _ in re2_items)
        total_re2 = len(re2_items)

        for name, target_df in (("re2_to_re3", re3),):
            h1 = h3 = n = 0
            chance_sum = 0.0
            for inc_id, g in target_df.groupby("incident_id", sort=True):
                fault = str(g["_fault"].iloc[0]).lower()
                rep = _build_diff_from_group(str(inc_id), g, thr)
                syms = symptoms_from_diff(rep)
                res = find_similar_incidents(store, syms, top_k=3, min_score=0.05)
                labs = [m.fault_label.lower() for m in res.matches]
                if labs and labs[0] == fault:
                    h1 += 1
                if fault in labs[:3]:
                    h3 += 1
                chance_sum += re2_fault_counts.get(fault, 0) / max(1, total_re2)
                n += 1
            out[name] = {
                "n": n,
                "same_fault_hit_at_1": round(h1 / max(1, n), 4),
                "same_fault_hit_at_3": round(h3 / max(1, n), 4),
                "chance_at_1": round(chance_sum / max(1, n), 4),
            }

        # RE2 LOSO (leave one system out: OB/SS/TT)
        l1 = l3 = ln = 0
        for hold in ("RE2-OB", "RE2-SS", "RE2-TT"):
            s_dir = Path(tmp) / f"loso_{hold}"
            _index_df(re2[re2["_suite_name"] != hold], s_dir)
            for inc_id, g in re2[re2["_suite_name"] == hold].groupby("incident_id", sort=True):
                fault = str(g["_fault"].iloc[0]).lower()
                syms = symptoms_from_diff(_build_diff_from_group(str(inc_id), g, thr))
                res = find_similar_incidents(s_dir, syms, top_k=3, min_score=0.05)
                labs = [m.fault_label.lower() for m in res.matches]
                if labs and labs[0] == fault:
                    l1 += 1
                if fault in labs[:3]:
                    l3 += 1
                ln += 1
        out["re2_loso_same_fault"] = {
            "n": ln,
            "same_fault_hit_at_1": round(l1 / max(1, ln), 4),
            "same_fault_hit_at_3": round(l3 / max(1, ln), 4),
        }

        # Check exact class-label overlap on ORCA2 & Nezha (taxonomies differ)
        orca_faults = set(orca["_fault"].astype(str).str.lower().unique())
        nezha_faults = set(nezha["_fault"].astype(str).str.lower().unique())
        out["taxonomy_overlap_note"] = {
            "re2_faults": sorted(re2_fault_counts),
            "orca2_exact_overlap": sorted(orca_faults & set(re2_fault_counts)),
            "nezha_exact_overlap": sorted(nezha_faults & set(re2_fault_counts)),
        }
    return out


def _eval_verify_adversarial(df: pd.DataFrame, thr: dict[str, float]) -> dict[str, Any]:
    truthful_blocked = exaggerated_caught = causal_caught = silent_caught = 0
    sample_truth_blocks: list[dict[str, Any]] = []
    sample_exag_misses: list[dict[str, Any]] = []
    n_total = n_silent = 0
    for inc_id, g in df.groupby("incident_id", sort=True):
        diff = _build_diff_from_group(str(inc_id), g, thr)
        if not diff.services:
            continue
        n_total += 1
        top = diff.services[0]
        obs_r = top.trace_p95_ratio if top.trace_p95_ratio is not None else 1.0
        obs_exc = top.metric_exceedance_rate * 100.0
        hs_clause = (
            f" Also check silent service {diff.hard_silent_service}."
            if diff.hard_silent_service
            else ""
        )
        ratio_clause = f"ratio {obs_r:.2f}x and " if top.trace_p95_ratio is not None else ""
        truthful = (
            f"Hypothesis consistent with telemetry: {top.service} shows {ratio_clause}"
            f"exceedance {obs_exc:.1f}%.{hs_clause}"
        )
        v_truth = verify_draft_against_diff(truthful, diff)
        if v_truth.verdict != "PASS":
            truthful_blocked += 1
            if len(sample_truth_blocks) < 3:
                sample_truth_blocks.append(
                    {
                        "id": str(inc_id),
                        "draft": truthful,
                        "findings": [f.kind + ": " + f.message for f in v_truth.findings],
                    }
                )

        bad_mult = obs_r * 3.0 + 2.0
        exag = f"Hypothesis: {top.service} latency jumped {bad_mult:.1f}x.{hs_clause}"
        v_ex = verify_draft_against_diff(exag, diff)
        if any(f.kind in ("NUMERIC_CONTRADICTION", "UNSUPPORTED_NUMBER") for f in v_ex.findings):
            exaggerated_caught += 1
        elif len(sample_exag_misses) < 3:
            sample_exag_misses.append(
                {
                    "id": str(inc_id),
                    "draft": exag,
                    "obs_r": obs_r,
                    "top_svc": top.service,
                    "services": [s.service for s in diff.services[:5]],
                }
            )

        causal = f"The outage was caused by {top.service}.{hs_clause}"
        if any(
            f.kind == "CAUSAL_OVERCLAIM" for f in verify_draft_against_diff(causal, diff).findings
        ):
            causal_caught += 1

        if diff.hard_silent_service:
            n_silent += 1
            blind = f"{diff.hard_silent_service} looked healthy with no errors."
            if any(
                f.kind == "SILENT_SERVICE_BLIND_SPOT"
                for f in verify_draft_against_diff(blind, diff).findings
            ):
                silent_caught += 1

    return {
        "n_incidents": n_total,
        "truthful_false_block_rate": round(truthful_blocked / max(1, n_total), 4),
        "exaggerated_catch_rate": round(exaggerated_caught / max(1, n_total), 4),
        "causal_overclaim_catch_rate": round(causal_caught / max(1, n_total), 4),
        "n_hard_silent_cases": n_silent,
        "sample_truth_blocks": sample_truth_blocks,
        "sample_exag_misses": sample_exag_misses,
        "silent_blind_spot_catch_rate": (round(silent_caught / n_silent, 4) if n_silent else None),
    }


def main() -> None:
    placebo = pd.read_parquet(
        "experiments/evaluation/e12_offline_multimodal_no_fault_v1/placebo_features.parquet"
    )
    rca_f = _load_rcaeval_faults()
    orca_all = pd.read_parquet("experiments/evaluation/openrca2_external_v1/features.parquet")
    orca_h = orca_all[orca_all["incident_id"].astype(str).str.endswith(":placebo")].copy()
    orca_f = orca_all[~orca_all["incident_id"].astype(str).str.endswith(":placebo")].copy()
    nezha_f = pd.read_parquet("experiments/evaluation/nezha_external_v1/features.parquet")

    re2_h_st = _incident_max_stats(
        placebo[placebo["incident_id"].astype(str).str.startswith("RE2")]
    )
    re3_h_st = _incident_max_stats(
        placebo[placebo["incident_id"].astype(str).str.startswith("RE3")]
    )
    re2_f_st = _incident_max_stats(rca_f[rca_f["_suite_grp"] == "RE2"])
    re3_f_st = _incident_max_stats(rca_f[rca_f["_suite_grp"] == "RE3"])
    orca_h_st = _incident_max_stats(orca_h)
    orca_f_st = _incident_max_stats(orca_f)
    nezha_f_st = _incident_max_stats(nezha_f)

    # Strictly calibrate on RE2 healthy windows ONLY (Bonferroni alpha=0.05/4=0.0125 per signal)
    alpha_bonf = 0.05 / 4.0
    cal_bonf = {
        "exc": round(max(0.412037, _conformal_q(re2_h_st["max_exc"].tolist(), alpha_bonf)), 6),
        "jsd": round(
            min(0.99, max(0.05, _conformal_q(re2_h_st["max_jsd"].tolist(), alpha_bonf))), 6
        ),
        "tr_ratio": round(max(1.5, _conformal_q(re2_h_st["max_tr_ratio"].tolist(), alpha_bonf)), 6),
        "tr_err": round(max(0.05, _conformal_q(re2_h_st["max_tr_err"].tolist(), alpha_bonf)), 6),
    }
    # Also compute alpha=0.05 per-signal quantiles for comparison
    cal_a05 = {
        "exc": round(max(0.412037, _conformal_q(re2_h_st["max_exc"].tolist(), 0.05)), 6),
        "jsd": round(min(0.99, max(0.05, _conformal_q(re2_h_st["max_jsd"].tolist(), 0.05))), 6),
        "tr_ratio": round(max(1.5, _conformal_q(re2_h_st["max_tr_ratio"].tolist(), 0.05)), 6),
        "tr_err": round(max(0.05, _conformal_q(re2_h_st["max_tr_err"].tolist(), 0.05)), 6),
    }
    m31_uncal = {"exc": 0.412037, "jsd": 0.25, "tr_ratio": 1.5, "tr_err": 0.05}

    splits = {
        "re2_healthy": re2_h_st,
        "re3_healthy": re3_h_st,
        "orca_healthy": orca_h_st,
        "re2_fault": re2_f_st,
        "re3_fault": re3_f_st,
        "orca_fault": orca_f_st,
        "nezha_fault": nezha_f_st,
    }
    comparison: dict[str, Any] = {}
    for label, cfg, use_sil, min_sig in (
        ("m31_uncalibrated_or", m31_uncal, True, 1),
        ("m35_re2_alpha05_or", cal_a05, True, 1),
        ("m35_re2_bonferroni_or", cal_bonf, True, 1),
        ("m35_re2_bonferroni_no_silence_or", cal_bonf, False, 1),
        ("m35_re2_alpha05_2ofN_plus_silence", cal_a05, True, 2),
    ):
        comparison[label] = {
            "thresholds": cfg,
            "use_silence": use_sil,
            "min_signals": min_sig,
            "results": {
                k: _eval_gate(
                    df,
                    exc_thr=cfg["exc"],
                    jsd_thr=cfg["jsd"],
                    tr_ratio_thr=cfg["tr_ratio"],
                    tr_err_thr=cfg["tr_err"],
                    use_silence=use_sil,
                    min_signals=min_sig,
                )
                for k, df in splits.items()
            },
        }

    # Evaluate memory & adversarial verify using calibrated Bonferroni thresholds
    mem_res = _eval_memory(
        rca_f[rca_f["_suite_grp"] == "RE2"],
        rca_f[rca_f["_suite_grp"] == "RE3"],
        orca_f,
        nezha_f,
        cal_bonf,
    )
    pooled_faults = pd.concat(
        [
            rca_f.assign(_src="rcaeval"),
            orca_f.assign(_src="orca2"),
            nezha_f.assign(_src="nezha"),
        ],
        ignore_index=True,
    )
    verify_res = _eval_verify_adversarial(pooled_faults, cal_bonf)

    out = {
        "experiment_id": "exp_m35_evidence_gate_calibration_v1",
        "dataset_name": "RE2,RE3,ORCA2,NEZHA",
        "incident_count": 898,
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "calibration_source": "RE2_healthy_placebo_270_only",
        "unit_mismatch_note": (
            "log_err_rate_delta in cached parquets is errors/sec, not fraction [0,1]; "
            "log_err_delta_threshold is NOT calibrated from parquet."
        ),
        "re2_healthy_quantiles": {
            "alpha_0.05": cal_a05,
            "alpha_bonferroni_0.0125": cal_bonf,
        },
        "diff_gate_comparison": comparison,
        "memory_symptom_retrieval": mem_res,
        "verify_adversarial_suite": verify_res,
    }
    (OUT_DIR / "results.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("Saved", OUT_DIR / "results.json")
    print("RE2 healthy Bonferroni thresholds:", cal_bonf)
    for name, block in comparison.items():
        r = block["results"]
        print(
            f"{name:34s} | FA: RE2={r['re2_healthy']['rate']:.3f} "
            f"RE3={r['re3_healthy']['rate']:.3f} ORCA={r['orca_healthy']['rate']:.3f} | "
            f"Recall: RE2={r['re2_fault']['rate']:.3f} RE3={r['re3_fault']['rate']:.3f} "
            f"ORCA={r['orca_fault']['rate']:.3f} NZ={r['nezha_fault']['rate']:.3f}"
        )
    print("Memory:", json.dumps(mem_res, indent=2))
    print("Verify:", json.dumps(verify_res, indent=2))


if __name__ == "__main__":
    main()
