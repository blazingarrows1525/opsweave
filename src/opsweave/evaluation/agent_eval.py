"""Phase 7/8 evaluation: E7 historical retrieval, E8 vs E9 verifier, calibration curve."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from opsweave.agents.workflow import build_investigation_graph
from opsweave.evaluation.metrics import expected_calibration_error
from opsweave.llm.provider import (
    DeterministicGroundedSynthesizer,
    DraftClaim,
    HypothesisDraft,
)
from opsweave.retrieval.benchmark import evaluate_retrieval_benchmark
from opsweave.retrieval.historical import (
    build_historical_incident_chunks,
    extract_unsupervised_anomaly_signature,
)
from opsweave.retrieval.hybrid import HybridKnowledgeIndex, build_runbook_index
from opsweave.schemas.multimodal import EvidenceItem


class _HallucinatingTestSynthesizer:
    """Test-only synthesizer injecting one fabricated evidence ID to test E8 vs E9."""

    def __init__(self) -> None:
        self._base = DeterministicGroundedSynthesizer()

    def synthesize(
        self,
        *,
        incident_id: str,
        top_candidates: list[tuple[str, float]],
        evidence_items: list[EvidenceItem],
        modalities_present: list[str],
    ) -> HypothesisDraft:
        draft = self._base.synthesize(
            incident_id=incident_id,
            top_candidates=top_candidates,
            evidence_items=evidence_items,
            modalities_present=modalities_present,
        )
        fake_claim = DraftClaim(
            claim_id=f"{incident_id}:hallucinated:1",
            claim_text="Fabricated trace span timeout confirmed on db-cluster-99.",
            claim_kind="observation",
            cited_evidence_ids=["ev:fabricated_trace_999"],
            expected_service_id=top_candidates[0][0] if top_candidates else None,
        )
        return draft.model_copy(update={"claims": [*draft.claims, fake_claim]})


def _case_signal_input(
    inc_id: str,
    g: pd.DataFrame,
    edges_df: pd.DataFrame,
    score_col: str,
    model_id: str,
) -> dict[str, Any]:
    g_sorted = g.sort_values(score_col, ascending=False)
    ranked = [
        {
            "service_id": str(r["candidate_service_id"]),
            "score": float(r[score_col]),
            "score_is_probability": score_col == "prob_calibrated",
            "model_id": model_id,
        }
        for r in g_sorted.to_dict(orient="records")
    ]
    mods: list[str] = []
    if float(g.get("has_metrics", pd.Series([1.0])).max()) > 0:
        mods.append("metrics")
    if "has_logs" in g.columns and float(g["has_logs"].max()) > 0:
        mods.append("logs")
    if "has_traces" in g.columns and float(g["has_traces"].max()) > 0:
        mods.append("traces")

    m_top = [
        {
            "service_id": str(r["candidate_service_id"]),
            "score": float(r.get("cusum_max", 0.0)),
            "summary": (
                f"CUSUM max={float(r.get('cusum_max', 0.0)):.2f}, "
                f"EWMA={float(r.get('ewma_max', 0.0)):.2f}"
            ),
            "source_ref": f"{inc_id}/metrics.parquet#{r['candidate_service_id']}",
        }
        for r in g.sort_values("cusum_max", ascending=False).head(3).to_dict(orient="records")
        if float(r.get("cusum_max", 0.0)) > 0
    ]
    l_top = (
        [
            {
                "service_id": str(r["candidate_service_id"]),
                "score": float(r.get("log_template_jsd", 0.0)),
                "summary": (
                    f"Log JSD={float(r.get('log_template_jsd', 0.0)):.3f}, "
                    f"err_delta={float(r.get('log_err_rate_delta', 0.0)):.4f}"
                ),
                "source_ref": f"{inc_id}/logs.parquet#{r['candidate_service_id']}",
            }
            for r in g.sort_values("log_template_jsd", ascending=False)
            .head(3)
            .to_dict(orient="records")
            if float(r.get("log_template_jsd", 0.0)) > 0
        ]
        if "log_template_jsd" in g.columns
        else []
    )
    t_top = (
        [
            {
                "service_id": str(r["candidate_service_id"]),
                "score": float(r.get("trace_self_p95_log_ratio", 0.0)),
                "summary": (
                    f"Trace self p95 lr={float(r.get('trace_self_p95_log_ratio', 0.0)):.3f}, "
                    f"err_rate_f={float(r.get('trace_error_rate_faulty', 0.0)):.4f}"
                ),
                "source_ref": f"{inc_id}/traces.parquet#{r['candidate_service_id']}",
            }
            for r in g.sort_values("trace_self_p95_log_ratio", ascending=False)
            .head(3)
            .to_dict(orient="records")
            if float(r.get("has_traces", 0.0)) > 0
        ]
        if "trace_self_p95_log_ratio" in g.columns
        else []
    )
    e_rows = (
        edges_df[edges_df["incident_id"] == inc_id].to_dict(orient="records")
        if not edges_df.empty and "incident_id" in edges_df.columns
        else []
    )
    clean_edges = [
        {
            "caller_service_id": str(e["caller_service_id"]),
            "callee_service_id": str(e["callee_service_id"]),
            "edge_semantics": str(e.get("edge_semantics", "observed_call")),
            "normal_call_count": int(e.get("normal_call_count", 0)),
            "faulty_call_count": int(e.get("faulty_call_count", 0)),
            "source_ref": str(e.get("source_ref", "")),
        }
        for e in e_rows
    ]
    return {
        "available_modalities": mods,
        "ranked_candidates": ranked,
        "incident_exceedance": (
            float(g["faulty_tp_rate"].max()) if "faulty_tp_rate" in g.columns else None
        ),
        "metrics": {"available": "metrics" in mods, "top_services": m_top},
        "logs": {"available": "logs" in mods, "top_services": l_top},
        "traces": {"available": "traces" in mods, "top_services": t_top},
        "dependency_edges": clean_edges,
        "query_hint": " ".join(mods) + " anomaly latency error",
    }


def run_phase7_phase8_evaluation(
    *,
    runbooks_dir: Path,
    retrieval_benchmark_path: Path,
    multimodal_features_path: Path,
    observed_edges_path: Path,
    out_path: Path,
) -> dict[str, object]:
    """Run runbook benchmark, E7 historical retrieval, E8 vs E9 verifier, and abstention curve."""
    t0 = time.perf_counter()
    rb_idx = build_runbook_index(runbooks_dir)
    rb_bench = evaluate_retrieval_benchmark(rb_idx, retrieval_benchmark_path, top_k=5)

    feats_df = pd.read_parquet(multimodal_features_path)
    edges_df = (
        pd.read_parquet(observed_edges_path) if observed_edges_path.exists() else pd.DataFrame()
    )

    # E7: Leave-one-event-group-out historical retrieval (service-only vs anomaly-signature)
    e7a_fault_hit1: list[float] = []
    e7a_fault_hit3: list[float] = []
    e7a_svc_hit3: list[float] = []
    e7b_fault_hit1: list[float] = []
    e7b_fault_hit3: list[float] = []
    e7b_svc_hit3: list[float] = []
    e7c_sig_only_hit1: list[float] = []
    e7c_sig_only_hit3: list[float] = []
    all_inc_meta = feats_df[feats_df["_label"] == 1][
        ["incident_id", "candidate_service_id", "_fault", "_event_group"]
    ].drop_duplicates()

    for row in all_inc_meta.to_dict(orient="records"):
        target_inc = str(row["incident_id"])
        target_grp = str(row["_event_group"])
        target_fault = str(row["_fault"])
        target_svc = str(row["candidate_service_id"])
        allowed = set(
            all_inc_meta[all_inc_meta["_event_group"] != target_grp]["incident_id"].astype(str)
        )
        h_chunks = build_historical_incident_chunks(
            feats_df, allowed_incident_ids=allowed, dataset_version="re2ob_eval"
        )
        h_idx = HybridKnowledgeIndex(h_chunks)
        g = feats_df[feats_df["incident_id"] == target_inc]
        top_m = str(g.sort_values("cusum_max", ascending=False)["candidate_service_id"].iloc[0])
        q_svc = f"{target_svc.split(':', 1)[-1]} {top_m.split(':', 1)[-1]}"
        hits_a = h_idx.search(
            q_svc, top_k=3, method="rrf_hybrid", source_type="historical_incident"
        )
        texts_a = [h.summary.lower() for h in hits_a]
        e7a_fault_hit1.append(
            1.0 if (texts_a and f"fault={target_fault.lower()}" in texts_a[0]) else 0.0
        )
        e7a_fault_hit3.append(
            1.0 if any(f"fault={target_fault.lower()}" in t for t in texts_a) else 0.0
        )
        e7a_svc_hit3.append(
            1.0 if any(f"root_cause_service={target_svc.lower()}" in t for t in texts_a) else 0.0
        )

        # Label-free anomaly signature strictly from target window's observed telemetry
        sig_toks = extract_unsupervised_anomaly_signature(g)
        q_both = f"{top_m.split(':', 1)[-1]} " + " ".join(sig_toks)
        hits_b = h_idx.search(
            q_both, top_k=3, method="rrf_hybrid", source_type="historical_incident"
        )
        texts_b = [h.summary.lower() for h in hits_b]
        e7b_fault_hit1.append(
            1.0 if (texts_b and f"fault={target_fault.lower()}" in texts_b[0]) else 0.0
        )
        e7b_fault_hit3.append(
            1.0 if any(f"fault={target_fault.lower()}" in t for t in texts_b) else 0.0
        )
        e7b_svc_hit3.append(
            1.0 if any(f"root_cause_service={target_svc.lower()}" in t for t in texts_b) else 0.0
        )

        q_sig = " ".join(sig_toks)
        hits_c = h_idx.search(
            q_sig, top_k=3, method="rrf_hybrid", source_type="historical_incident"
        )
        texts_c = [h.summary.lower() for h in hits_c]
        e7c_sig_only_hit1.append(
            1.0 if (texts_c and f"fault={target_fault.lower()}" in texts_c[0]) else 0.0
        )
        e7c_sig_only_hit3.append(
            1.0 if any(f"fault={target_fault.lower()}" in t for t in texts_c) else 0.0
        )

    # E8 vs E9: Verifier ON vs OFF on real cases + injected fabricated-citation probe
    sample_cases = all_inc_meta.sort_values("incident_id").head(15).to_dict(orient="records")
    first_inc = str(sample_cases[0]["incident_id"])
    first_grp = str(sample_cases[0]["_event_group"])
    hist_allowed = set(
        all_inc_meta[all_inc_meta["_event_group"] != first_grp]["incident_id"].astype(str)
    )
    h_idx_demo = HybridKnowledgeIndex(
        build_historical_incident_chunks(
            feats_df, allowed_incident_ids=hist_allowed, dataset_version="re2ob_eval"
        )
    )

    # Score using unsupervised normalised CUSUM rank score for workflow E8/E9 demo
    e8_results: dict[str, int] = {
        "total_claims": 0,
        "supported": 0,
        "caught_fake": 0,
        "resolved_refs": 0,
        "total_refs": 0,
    }
    e9_results: dict[str, int] = {
        "total_claims": 0,
        "supported": 0,
        "caught_fake": 0,
        "resolved_refs": 0,
        "total_refs": 0,
    }

    for verifier_on, bucket in ((True, e8_results), (False, e9_results)):
        wf = build_investigation_graph(
            runbook_index=rb_idx,
            historical_index=h_idx_demo,
            synthesizer=_HallucinatingTestSynthesizer(),
        )
        for idx, row in enumerate(sample_cases):
            inc_id = str(row["incident_id"])
            g = feats_df[feats_df["incident_id"] == inc_id].copy()
            cmax = max(float(g["cusum_max"].max()), 1e-6)
            g["norm_score"] = g["cusum_max"] / cmax
            sig = _case_signal_input(inc_id, g, edges_df, "norm_score", "M1c_cusum_norm")
            out = wf.invoke(
                {
                    "investigation_id": f"eval:{verifier_on}:{idx}",
                    "incident_id": inc_id,
                    "system_id": "ob",
                    "environment": "benchmark_rcaeval",
                    "enable_verifier": verifier_on,
                    "signal_summary_input": sig,
                    "sufficiency_policy": {
                        "min_top_score": 0.35,
                        "min_margin": 0.10,
                        "min_modalities": 1,
                    },
                },
                config={"configurable": {"thread_id": f"eval-{verifier_on}-{idx}"}},
            )
            rep = out["report"]
            for vc in rep["verified_claims"]:
                bucket["total_claims"] += 1
                if vc["supported"]:
                    bucket["supported"] += 1
                bucket["total_refs"] += len(vc["cited_evidence_ids"])
                bucket["resolved_refs"] += len(vc["resolved_evidence_ids"])
                if "hallucinated" in vc["claim_id"] and not vc["supported"]:
                    bucket["caught_fake"] += 1

    # Abstention evaluation on synthetic unanswerable / contradiction / data-failure probes
    wf_clean = build_investigation_graph(runbook_index=rb_idx, historical_index=h_idx_demo)
    probes: list[tuple[str, dict[str, Any], str]] = [
        (
            "probe:empty",
            {"available_modalities": [], "ranked_candidates": []},
            "DATA_QUALITY_FAILURE",
        ),
        (
            "probe:low_score",
            {
                "available_modalities": ["metrics"],
                "ranked_candidates": [{"service_id": "ob:a", "score": 0.12}],
                "metrics": {
                    "top_services": [{"service_id": "ob:a", "score": 0.12, "summary": "weak"}]
                },
            },
            "INSUFFICIENT_EVIDENCE",
        ),
        (
            "probe:contradict",
            {
                "available_modalities": ["metrics", "traces"],
                "ranked_candidates": [
                    {"service_id": "ob:a", "score": 0.9},
                    {"service_id": "ob:b", "score": 0.2},
                ],
                "metrics": {"top_services": [{"service_id": "ob:a", "score": 0.9, "summary": "m"}]},
                "traces": {"top_services": [{"service_id": "ob:b", "score": 0.85, "summary": "t"}]},
                "flag_modality_disagreement": True,
            },
            "CONFLICTING_EVIDENCE",
        ),
        (
            "probe:margin",
            {
                "available_modalities": ["metrics"],
                "ranked_candidates": [
                    {"service_id": "ob:a", "score": 0.80},
                    {"service_id": "ob:b", "score": 0.77},
                ],
                "metrics": {
                    "top_services": [{"service_id": "ob:a", "score": 0.80, "summary": "m"}]
                },
            },
            "LOW_CONFIDENCE",
        ),
    ]
    probe_outcomes = []
    probe_correct = 0
    for pid, sig, expected_status in probes:
        res = wf_clean.invoke(
            {
                "investigation_id": pid,
                "incident_id": pid,
                "system_id": "ob",
                "environment": "synthetic_probe",
                "signal_summary_input": sig,
                "sufficiency_policy": {
                    "min_top_score": 0.35,
                    "min_margin": 0.10,
                    "min_modalities": 1,
                },
            },
            config={"configurable": {"thread_id": pid}},
        )
        got = res["report"]["status"]
        ok = got == expected_status
        probe_correct += int(ok)
        probe_outcomes.append({"probe_id": pid, "expected": expected_status, "got": got, "ok": ok})

    # Coverage-vs-accuracy curve on normalised CUSUM margin across all RE2-OB cases
    margin_records = []
    for _inc_id, g in feats_df.groupby("incident_id", sort=True):
        cmax = max(float(g["cusum_max"].max()), 1e-6)
        gs = g.assign(s=g["cusum_max"] / cmax).sort_values("s", ascending=False)
        top_label = int(gs["_label"].iloc[0])
        top_s = float(gs["s"].iloc[0])
        sec_s = float(gs["s"].iloc[1]) if len(gs) > 1 else 0.0
        margin_records.append((top_s - sec_s, top_label, top_s))
    curve = []
    for thr in (0.0, 0.05, 0.10, 0.20, 0.35, 0.50):
        kept = [r for r in margin_records if r[0] >= thr]
        cov = len(kept) / max(1, len(margin_records))
        acc = float(np.mean([r[1] for r in kept])) if kept else None
        curve.append(
            {
                "min_margin": thr,
                "answered_cases": len(kept),
                "coverage": round(cov, 4),
                "selective_acc_at_1": round(acc, 4) if acc is not None else None,
            }
        )

    y_top = np.asarray([r[1] for r in margin_records], dtype="float64")
    p_top = np.asarray([r[2] for r in margin_records], dtype="float64")

    report: dict[str, object] = {
        "experiment_id": "exp_phase7_phase8_rag_langgraph_verifier_v2",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "source_features_path": str(multimodal_features_path.as_posix()),
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        "runbook_retrieval_benchmark": rb_bench,
        "E7a_service_only_logo": {
            "n_cases": len(e7a_fault_hit1),
            "same_fault_hit_at_1": round(float(np.mean(e7a_fault_hit1)), 4)
            if e7a_fault_hit1
            else 0.0,
            "same_fault_hit_at_3": round(float(np.mean(e7a_fault_hit3)), 4)
            if e7a_fault_hit3
            else 0.0,
            "same_service_hit_at_3": round(float(np.mean(e7a_svc_hit3)), 4)
            if e7a_svc_hit3
            else 0.0,
        },
        "E7b_anomaly_signature_plus_top_metric_logo": {
            "n_cases": len(e7b_fault_hit1),
            "note": "Strictly unsupervised anomaly regime tokens; _event_group excluded.",
            "same_fault_hit_at_1": round(float(np.mean(e7b_fault_hit1)), 4)
            if e7b_fault_hit1
            else 0.0,
            "same_fault_hit_at_3": round(float(np.mean(e7b_fault_hit3)), 4)
            if e7b_fault_hit3
            else 0.0,
            "same_service_hit_at_3": round(float(np.mean(e7b_svc_hit3)), 4)
            if e7b_svc_hit3
            else 0.0,
        },
        "E7c_anomaly_signature_only_logo": {
            "n_cases": len(e7c_sig_only_hit1),
            "note": "Service-agnostic fault-regime retrieval across different services.",
            "same_fault_hit_at_1": round(float(np.mean(e7c_sig_only_hit1)), 4)
            if e7c_sig_only_hit1
            else 0.0,
            "same_fault_hit_at_3": round(float(np.mean(e7c_sig_only_hit3)), 4)
            if e7c_sig_only_hit3
            else 0.0,
        },
        "E7_historical_retrieval_logo": {
            "n_cases": len(e7b_fault_hit1),
            "note": "Unsupervised anomaly-signature + top-metric query; E7a kept for comparison.",
            "same_fault_hit_at_1": round(float(np.mean(e7b_fault_hit1)), 4)
            if e7b_fault_hit1
            else 0.0,
            "same_fault_hit_at_3": round(float(np.mean(e7b_fault_hit3)), 4)
            if e7b_fault_hit3
            else 0.0,
            "same_service_hit_at_3": round(float(np.mean(e7b_svc_hit3)), 4)
            if e7b_svc_hit3
            else 0.0,
        },
        "E8_with_verifier_hallucination_probe": {
            **e8_results,
            "fake_claim_catch_rate": round(
                e8_results["caught_fake"] / max(1, len(sample_cases)), 4
            ),
            "citation_resolution_rate": round(
                e8_results["resolved_refs"] / max(1, e8_results["total_refs"]), 4
            ),
        },
        "E9_without_verifier_hallucination_probe": {
            **e9_results,
            "fake_claim_catch_rate": round(
                e9_results["caught_fake"] / max(1, len(sample_cases)), 4
            ),
            "unsupported_claim_escape_rate": round(
                (len(sample_cases) - e9_results["caught_fake"]) / max(1, len(sample_cases)), 4
            ),
        },
        "abstention_probes": {
            "passed": probe_correct,
            "total": len(probes),
            "outcomes": probe_outcomes,
        },
        "selective_coverage_curve_cusum_margin": curve,
        "cusum_top1_margin_ece_diagnostic": expected_calibration_error(y_top, p_top, n_bins=10),
        "first_sample_incident": first_inc,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
