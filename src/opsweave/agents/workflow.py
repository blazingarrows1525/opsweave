"""Bounded 19-node LangGraph investigation workflow (Section 13)."""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from datetime import UTC, datetime
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from opsweave.agents.state import GRAPH_VERSION, InvestigationReport, InvestigationState, NodeTiming
from opsweave.common.security import sha256_bytes
from opsweave.llm.provider import DeterministicGroundedSynthesizer, HypothesisSynthesizer
from opsweave.observability.tracing import TracerLike, get_default_tracer, node_span
from opsweave.retrieval.hybrid import HybridKnowledgeIndex
from opsweave.schemas.multimodal import EvidenceItem, SufficiencyDecision, VerifiedClaim
from opsweave.verification.verifier import (
    HEALTHY_EXCEEDANCE_THRESHOLD,
    evaluate_evidence_sufficiency,
    recommended_min_top_score_for_model,
    verify_claim,
)


def _timed(
    state: InvestigationState, node_name: str, t0: float, status: str = "ok"
) -> list[dict[str, Any]]:
    timings = list(state.get("node_timings", []))
    timings.append(
        NodeTiming(
            node=node_name,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            status=status,
        ).model_dump(mode="json")
    )
    return timings


def compose_report(state: InvestigationState) -> InvestigationReport:
    """Build the report contract from graph state (also used for reports awaiting review)."""
    hyp = state.get("hypotheses") or {}
    tw = state.get("time_window") or {}
    raw_dec = state.get("sufficiency_decision")
    decision = (
        SufficiencyDecision.model_validate(raw_dec)
        if raw_dec is not None
        else SufficiencyDecision(
            status="DATA_QUALITY_FAILURE",
            modalities_present=list(state.get("available_modalities", [])),
            supporting_signal_count=0,
            contradiction_count=0,
            reasons=list(state.get("errors", [])) or ["workflow_aborted_before_gate"],
        )
    )
    return InvestigationReport(
        investigation_id=str(state.get("investigation_id", "inv:unknown")),
        incident_id=str(state.get("incident_id", "unknown")),
        system_id=str(state.get("system_id", "unknown")),
        environment=str(state.get("environment", "benchmark_rcaeval")),
        time_window_start_utc=tw.get("start_utc"),
        time_window_end_utc=tw.get("end_utc"),
        summary=str(hyp.get("summary_text", "")),
        status=decision.status,
        abstention_reason=state.get("abstention_reason"),
        human_review_status=str(state.get("human_review_status", "not_required")),
        human_review_notes=str(state.get("human_review_notes", "")),
        data_availability=list(state.get("available_modalities", [])),
        data_quality_warnings=list(state.get("warnings", [])),
        ranked_candidates=list(state.get("ranked_candidates", [])),
        timeline_events=list(state.get("timeline_events", [])),
        dependency_edges=list((state.get("service_topology") or {}).get("edges", [])),
        evidence_items=[EvidenceItem.model_validate(d) for d in state.get("evidence_pack", [])],
        historical_matches=[
            EvidenceItem.model_validate(d) for d in state.get("retrieved_incidents", [])
        ],
        runbook_references=[
            EvidenceItem.model_validate(d) for d in state.get("retrieved_runbooks", [])
        ],
        verified_claims=[
            VerifiedClaim.model_validate(d) for d in state.get("verification_results", [])
        ],
        sufficiency=decision,
        read_only_next_checks=list(hyp.get("read_only_next_checks", [])),
        provider_name=str(hyp.get("provider_name", "deterministic")),
        model_id=str(hyp.get("model_id", "deterministic_grounded_v1")),
        graph_version=GRAPH_VERSION,
        created_at_utc=datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        node_timings=[NodeTiming.model_validate(t) for t in state.get("node_timings", [])],
        errors=list(state.get("errors", [])),
        warnings=list(state.get("warnings", [])),
    )


def build_investigation_graph(
    *,
    runbook_index: HybridKnowledgeIndex | None = None,
    historical_index: HybridKnowledgeIndex | None = None,
    synthesizer: HypothesisSynthesizer | None = None,
    checkpointer: Any | None = None,
    persist_callback: Any | None = None,
    tracer: TracerLike | None = None,
    node_timeout_s: float | None = None,
    cancel_event: threading.Event | None = None,
) -> Any:
    """Compile the explicit, bounded OpsWeave LangGraph investigation workflow."""
    synth = synthesizer or DeterministicGroundedSynthesizer()
    saver = checkpointer if checkpointer is not None else MemorySaver()
    active_tracer = tracer if tracer is not None else get_default_tracer()
    env_to = os.getenv("OPSWEAVE_NODE_TIMEOUT_S", "").strip()
    timeout_s = (
        node_timeout_s if node_timeout_s is not None else (float(env_to) if env_to else None)
    )

    def _traced(name: str, fn: Any) -> Any:
        def _wrapped(state: InvestigationState) -> dict[str, Any]:
            with node_span(active_tracer, name, graph_version=GRAPH_VERSION) as span:
                t0 = time.perf_counter()
                if (
                    cancel_event is not None
                    and cancel_event.is_set()
                    and name not in ("report_builder", "persist_result")
                ):
                    errs = list(state.get("errors", []))
                    errs.append(f"node_cancelled:{name}")
                    if span is not None:
                        span.set_attribute("opsweave.status", "cancelled")
                    return {
                        "errors": errs,
                        "abstention_status": "DATA_QUALITY_FAILURE",
                        "node_timings": _timed(state, name, t0, "cancelled"),
                    }
                if timeout_s is not None and timeout_s > 0 and name != "human_review":
                    ex = ThreadPoolExecutor(max_workers=1)
                    try:
                        fut = ex.submit(fn, state)
                        out: dict[str, Any] = fut.result(timeout=timeout_s)
                    except FuturesTimeoutError:
                        fut.cancel()
                        errs = list(state.get("errors", []))
                        errs.append(f"node_timeout:{name}:{timeout_s:.1f}s")
                        if span is not None:
                            span.record_exception(TimeoutError(f"{name} exceeded {timeout_s:.1f}s"))
                            span.set_attribute("opsweave.status", "timeout")
                        return {
                            "errors": errs,
                            "abstention_status": "DATA_QUALITY_FAILURE",
                            "node_timings": _timed(state, name, t0, "timeout"),
                        }
                    finally:
                        ex.shutdown(wait=False, cancel_futures=True)
                else:
                    out = fn(state)
                if span is not None:
                    timings = out.get("node_timings") or []
                    last_status = str(timings[-1].get("status", "ok")) if timings else "ok"
                    span.set_attribute("opsweave.status", last_status)
                return out

        return _wrapped

    def intake_validate(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        errs = list(state.get("errors", []))
        if not state.get("incident_id") or not state.get("system_id"):
            errs.append("missing_required_incident_or_system_id")
        return {
            "errors": errs,
            "warnings": list(state.get("warnings", [])),
            "retrieval_retries": int(state.get("retrieval_retries", 0)),
            "max_retrieval_retries": min(int(state.get("max_retrieval_retries", 1)), 2),
            "enable_verifier": bool(state.get("enable_verifier", True)),
            "human_review_status": "pending"
            if state.get("require_human_review", False)
            else "not_required",
            "node_timings": _timed(state, "intake_validate", t0, "error" if errs else "ok"),
        }

    def resolve_window(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        tw = dict(state.get("time_window") or {"start_utc": None, "end_utc": None})
        return {
            "time_window": tw,
            "node_timings": _timed(state, "resolve_window", t0),
        }

    def load_telemetry(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        sig = dict(state.get("signal_summary_input") or {})
        mods = sorted(
            set(sig.get("available_modalities") or state.get("available_modalities") or [])
        )
        return {
            "available_modalities": mods,
            "signal_summary_input": sig,
            "node_timings": _timed(state, "load_telemetry", t0),
        }

    def quality_check(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        dq = dict(state.get("data_quality_report") or {})
        mods = list(state.get("available_modalities", []))
        warnings = list(state.get("warnings", []))
        if not mods:
            dq["critical_failure"] = True
            warnings.append("no_telemetry_modalities_available")
        if dq.get("missing_value_ratio", 0.0) and float(dq["missing_value_ratio"]) > 0.25:
            warnings.append(f"high_missing_ratio:{dq['missing_value_ratio']}")
        raw_base_s = (state.get("signal_summary_input") or {}).get("baseline_duration_s")
        if (
            isinstance(raw_base_s, (int, float))
            and not isinstance(raw_base_s, bool)
            and float(raw_base_s) < 600.0
        ):
            warnings.append(
                f"short_baseline_warning:baseline_s={round(float(raw_base_s), 1)}"
                "<600.0:upload_false_alarms_elevated_below_10m"
            )
        return {
            "data_quality_report": dq,
            "warnings": warnings,
            "node_timings": _timed(state, "quality_check", t0),
        }

    def metric_analysis(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        sig = state.get("signal_summary_input") or {}
        has_m = "metrics" in state.get("available_modalities", [])
        m_out = (
            dict(sig.get("metrics") or {}) if has_m else {"available": False, "top_services": []}
        )
        m_out.setdefault("available", has_m)
        return {"metric_analysis": m_out, "node_timings": _timed(state, "metric_analysis", t0)}

    def log_analysis(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        sig = state.get("signal_summary_input") or {}
        has_l = "logs" in state.get("available_modalities", [])
        l_out = dict(sig.get("logs") or {}) if has_l else {"available": False, "top_services": []}
        l_out.setdefault("available", has_l)
        return {"log_analysis": l_out, "node_timings": _timed(state, "log_analysis", t0)}

    def trace_analysis(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        sig = state.get("signal_summary_input") or {}
        has_t = "traces" in state.get("available_modalities", [])
        t_out = dict(sig.get("traces") or {}) if has_t else {"available": False, "top_services": []}
        t_out.setdefault("available", has_t)
        return {"trace_analysis": t_out, "node_timings": _timed(state, "trace_analysis", t0)}

    def align_timeline(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        events: list[dict[str, Any]] = []
        tw = state.get("time_window") or {}
        if tw.get("start_utc"):
            events.append(
                {
                    "ts_utc": tw["start_utc"],
                    "kind": "window_start",
                    "summary": "Incident window start",
                }
            )
        for mod_key, mod_name in (
            ("metric_analysis", "metrics"),
            ("log_analysis", "logs"),
            ("trace_analysis", "traces"),
        ):
            block = state.get(mod_key) or {}
            if not isinstance(block, dict):
                continue
            for item in block.get("top_services", [])[:3]:
                events.append(
                    {
                        "ts_utc": item.get("ts_utc") or tw.get("start_utc"),
                        "kind": f"{mod_name}_anomaly",
                        "service_id": item.get("service_id"),
                        "score": item.get("score"),
                        "summary": item.get("summary")
                        or f"{mod_name} signal on {item.get('service_id')}",
                    }
                )
        events.sort(key=lambda e: (str(e.get("ts_utc") or ""), str(e.get("kind") or "")))
        return {"timeline_events": events, "node_timings": _timed(state, "align_timeline", t0)}

    def topology_analysis(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        sig = state.get("signal_summary_input") or {}
        edges = list(sig.get("dependency_edges") or [])
        return {
            "service_topology": {
                "edge_count": len(edges),
                "is_causal": False,
                "edges": edges[:50],
            },
            "node_timings": _timed(state, "topology_analysis", t0),
        }

    def root_cause_ranker(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        sig = state.get("signal_summary_input") or {}
        cands = list(sig.get("ranked_candidates") or [])
        cands.sort(key=lambda c: (-float(c.get("score", 0.0)), str(c.get("service_id", ""))))
        # Ensure explicit 1-indexed ranks
        ranked = [
            {
                "rank": idx,
                "service_id": str(c["service_id"]),
                "score": round(float(c["score"]), 6),
                "score_is_probability": bool(c.get("score_is_probability", False)),
                "model_id": str(c.get("model_id", "unknown")),
            }
            for idx, c in enumerate(cands, start=1)
        ]
        # Construct typed EvidenceItems strictly from supplied modality observations
        ev_pack: list[dict[str, Any]] = []
        inc_id = str(state.get("incident_id", "UNKNOWN"))
        tw = state.get("time_window") or {}
        for mod_key, ev_type in (
            ("metric_analysis", "metric_anomaly"),
            ("log_analysis", "log_anomaly"),
            ("trace_analysis", "trace_anomaly"),
        ):
            block = state.get(mod_key) or {}
            if not isinstance(block, dict):
                continue
            for idx, item in enumerate(block.get("top_services", [])[:5], start=1):
                svc = str(item["service_id"])
                summary = str(item.get("summary") or f"{ev_type} score={item.get('score')}")
                sref = str(item.get("source_ref") or f"{inc_id}/{ev_type}#{svc}")
                ev_id = f"ev:{inc_id}:{ev_type}:{idx}"
                digest = sha256_bytes(summary.encode("utf-8"))
                ev_item = EvidenceItem(
                    evidence_id=ev_id,
                    incident_id=inc_id,
                    evidence_type=ev_type,  # type: ignore[arg-type]
                    source_uri=sref.split("#", 1)[0],
                    exact_locator=sref,
                    time_window_start_utc=tw.get("start_utc"),  # type: ignore[arg-type]
                    time_window_end_utc=tw.get("end_utc"),  # type: ignore[arg-type]
                    service_ids=[svc],
                    summary=summary,
                    structured_facts={"score": float(item.get("score", 0.0))},
                    trust_level="untrusted_telemetry",
                    redacted=True,
                    integrity_sha256=digest,
                )
                ev_pack.append(ev_item.model_dump(mode="json"))

        return {
            "ranked_candidates": ranked,
            "evidence_pack": ev_pack,
            "node_timings": _timed(state, "root_cause_ranker", t0),
        }

    def historical_retrieval(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        if historical_index is None:
            return {
                "retrieved_incidents": [],
                "node_timings": _timed(state, "historical_retrieval", t0, "skipped_no_index"),
            }
        ranked = state.get("ranked_candidates") or []
        sig = state.get("signal_summary_input") or {}
        q_parts = [str(sig.get("query_hint") or "")]
        if ranked:
            q_parts.append(str(ranked[0]["service_id"]).split(":", 1)[-1])
        q_parts.extend(state.get("available_modalities", []))
        hits = historical_index.search(
            " ".join(q_parts).strip() or "incident",
            top_k=3,
            method="rrf_hybrid",
            incident_id=str(state.get("incident_id", "UNKNOWN")),
            source_type="historical_incident",
        )
        # Never allow self-retrieval leakage!
        inc_id = str(state.get("incident_id", ""))
        safe_hits = [
            h.model_dump(mode="json") for h in hits if h.structured_facts.get("doc_id") != inc_id
        ]
        return {
            "retrieved_incidents": safe_hits,
            "node_timings": _timed(state, "historical_retrieval", t0),
        }

    def runbook_retrieval(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        if runbook_index is None:
            return {
                "retrieved_runbooks": [],
                "node_timings": _timed(state, "runbook_retrieval", t0, "skipped_no_index"),
            }
        ranked = state.get("ranked_candidates") or []
        sig = state.get("signal_summary_input") or {}
        retry_n = int(state.get("retrieval_retries", 0))
        q_parts = [str(sig.get("query_hint") or "")]
        if ranked:
            q_parts.append(str(ranked[0]["service_id"]).split(":", 1)[-1])
        if retry_n > 0:
            q_parts.append("latency delay error saturation packet loss socket")
        hits = runbook_index.search(
            " ".join(q_parts).strip() or "microservice anomaly",
            top_k=3 + retry_n,
            method="rrf_hybrid",
            incident_id=str(state.get("incident_id", "UNKNOWN")),
            source_type="runbook_chunk",
        )
        return {
            "retrieved_runbooks": [h.model_dump(mode="json") for h in hits],
            "node_timings": _timed(state, "runbook_retrieval", t0),
        }

    def hypothesis_builder(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        ev_items = [
            EvidenceItem.model_validate(d)
            for d in (
                list(state.get("evidence_pack", []))
                + list(state.get("retrieved_incidents", []))
                + list(state.get("retrieved_runbooks", []))
            )
        ]
        cands = [
            (str(c["service_id"]), float(c["score"])) for c in state.get("ranked_candidates", [])
        ]
        draft = synth.synthesize(
            incident_id=str(state.get("incident_id", "UNKNOWN")),
            top_candidates=cands,
            evidence_items=ev_items,
            modalities_present=list(state.get("available_modalities", [])),
        )
        return {
            "hypotheses": draft.model_dump(mode="json"),
            "warnings": [*state.get("warnings", []), *draft.warnings],
            "node_timings": _timed(state, "hypothesis_builder", t0),
        }

    def evidence_verifier(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        ev_items = [
            EvidenceItem.model_validate(d)
            for d in (
                list(state.get("evidence_pack", []))
                + list(state.get("retrieved_incidents", []))
                + list(state.get("retrieved_runbooks", []))
            )
        ]
        ev_index = {e.evidence_id: e for e in ev_items}
        sig = state.get("signal_summary_input") or {}
        contradiction_count = int(sig.get("explicit_contradictions", 0))

        # Calibrated cross-modality disagreement check (ADR-0012).
        # Fitted strictly on RE2 quiet placebo windows (q99, 20% relative margin):
        # 0.0% RE2 / 1.1% RE3 placebo rate vs 8.1% real faults (21/29 contain GT).
        # Because real incidents often peak on different services per modality,
        # emit an advisory warning rather than forcing CONFLICTING_EVIDENCE abstention
        # unless the caller explicitly sets flag_modality_disagreement=True.
        calibrated_thresholds = {
            "metric_analysis": 17572.5,
            "log_analysis": 0.4985,
            "trace_analysis": 0.6502,
        }
        advisory_margin_frac = 0.2
        top_mod_leaders: dict[str, str] = {}
        advisory_leaders: dict[str, str] = {}
        for mod_key in ("metric_analysis", "log_analysis", "trace_analysis"):
            blk = state.get(mod_key) or {}
            if isinstance(blk, dict) and blk.get("top_services"):
                top_list = blk["top_services"]
                top_item = top_list[0]
                top_score = float(top_item.get("score", 0.0))
                if top_score >= float(sig.get("strong_signal_threshold", 0.5)):
                    top_mod_leaders[mod_key] = str(top_item["service_id"])
                runner_up = float(top_list[1].get("score", 0.0)) if len(top_list) > 1 else 0.0
                cal_thr = calibrated_thresholds[mod_key]
                if top_score > cal_thr and (top_score - runner_up) >= advisory_margin_frac * max(
                    top_score, 1e-9
                ):
                    advisory_leaders[mod_key] = str(top_item["service_id"])
        warnings_out = list(state.get("warnings", []))
        if len(set(advisory_leaders.values())) >= 2:
            leader_desc = ", ".join(
                f"{k.removesuffix('_analysis')}={v}" for k, v in sorted(advisory_leaders.items())
            )
            warnings_out.append(
                "Cross-modality leader disagreement (advisory, non-abstaining per ADR-0012): "
                f"{leader_desc}."
            )
        if len(set(top_mod_leaders.values())) >= 2 and bool(
            sig.get("flag_modality_disagreement", False)
        ):
            contradiction_count += 1

        verified_rows: list[dict[str, Any]] = []
        hyp = state.get("hypotheses") or {}
        enable_verifier = bool(state.get("enable_verifier", True))
        for raw_claim in hyp.get("claims", []):
            if enable_verifier:
                vc = verify_claim(
                    claim_id=str(raw_claim["claim_id"]),
                    claim_text=str(raw_claim["claim_text"]),
                    claim_kind=raw_claim["claim_kind"],
                    cited_evidence_ids=list(raw_claim.get("cited_evidence_ids", [])),
                    evidence_index=ev_index,
                    expected_service_id=raw_claim.get("expected_service_id"),
                    expected_incident_id=str(state.get("incident_id", "UNKNOWN")),
                )
            else:
                # E9 ablation: bypass claim verification to measure unsupported-claim exposure
                vc = VerifiedClaim(
                    claim_id=str(raw_claim["claim_id"]),
                    claim_text=str(raw_claim["claim_text"]),
                    claim_kind=raw_claim["claim_kind"],
                    cited_evidence_ids=list(raw_claim.get("cited_evidence_ids", [])),
                    resolved_evidence_ids=list(raw_claim.get("cited_evidence_ids", [])),
                    unresolved_evidence_ids=[],
                    contradicting_evidence_ids=[],
                    supported=True,
                    issues=["verifier_disabled_ablation"],
                )
            verified_rows.append(vc.model_dump(mode="json"))

        return {
            "verification_results": verified_rows,
            "contradiction_count": contradiction_count,
            "warnings": warnings_out,
            "node_timings": _timed(state, "evidence_verifier", t0),
        }

    def sufficiency_gate(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        policy = state.get("sufficiency_policy") or {}
        dq = state.get("data_quality_report") or {}
        cands = [
            (str(c["service_id"]), float(c["score"])) for c in state.get("ranked_candidates", [])
        ]
        top_svc = cands[0][0] if cands else None
        ev_items = state.get("evidence_pack", [])
        supporting_cnt = sum(1 for e in ev_items if top_svc and top_svc in e.get("service_ids", []))
        ranked = state.get("ranked_candidates", [])
        calibrated = bool(ranked and ranked[0].get("score_is_probability", False))
        raw_exceedance = (state.get("signal_summary_input") or {}).get("incident_exceedance")
        exceedance = float(raw_exceedance) if raw_exceedance is not None else None
        warnings = list(state.get("warnings", []))
        if exceedance is None:
            warnings.append("incident_exceedance_unavailable:healthy_window_check_skipped")
        elif calibrated and exceedance <= HEALTHY_EXCEEDANCE_THRESHOLD:
            warnings.append(
                f"metrics_within_healthy_range:{exceedance:.4f}<={HEALTHY_EXCEEDANCE_THRESHOLD:.4f}"
                ":conclusion_rests_on_logs_and_traces"
            )
        decision = evaluate_evidence_sufficiency(
            ranked_candidates=cands,
            modalities_present=list(state.get("available_modalities", [])),
            supporting_signal_count=supporting_cnt,
            contradiction_count=int(state.get("contradiction_count", 0)),
            data_quality_failed=bool(dq.get("critical_failure", False))
            or bool(state.get("errors")),
            min_top_score=float(
                policy["min_top_score"]
                if policy.get("min_top_score") is not None
                else recommended_min_top_score_for_model(
                    str(ranked[0].get("model_id")) if ranked and ranked[0].get("model_id") else None
                )
            ),
            min_margin=float(policy.get("min_margin", 0.10)),
            min_modalities=int(policy.get("min_modalities", 1)),
            incident_exceedance=exceedance,
            score_is_calibrated=calibrated,
            confidence_candidates=(state.get("signal_summary_input") or {}).get(
                "confidence_candidates"
            ),
            min_confidence_score=(state.get("signal_summary_input") or {}).get(
                "min_confidence_score"
            ),
        )
        return {
            "sufficiency_decision": decision.model_dump(mode="json"),
            "abstention_status": decision.status,
            "abstention_reason": "; ".join(decision.reasons)
            if decision.status != "SUPPORTED_HYPOTHESIS"
            else None,
            "warnings": list(dict.fromkeys(warnings)),
            "node_timings": _timed(state, "sufficiency_gate", t0),
        }

    def bounded_retrieval_retry(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        return {
            "retrieval_retries": int(state.get("retrieval_retries", 0)) + 1,
            "node_timings": _timed(state, "bounded_retrieval_retry", t0),
        }

    def human_review(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        if not state.get("require_human_review", False):
            # Conflicting or unusable evidence: already an abstention, flagged for follow-up.
            return {
                "human_review_status": "recommended",
                "node_timings": _timed(state, "human_review", t0),
            }
        # Pauses here until Command(resume=...). The node re-runs from its start on resume.
        verdict = interrupt({"question": "approve_or_reject_report"})
        notes = str(verdict.get("notes", ""))
        update: dict[str, Any] = {
            "human_review_status": "approved" if verdict["approved"] else "rejected",
            "human_review_notes": notes,
            "node_timings": _timed(state, "human_review", t0),
        }
        if not verdict["approved"]:
            # Rejection always withdraws the hypothesis; approval never upgrades an abstention.
            reason = "rejected_by_analyst"
            raw_dec = state.get("sufficiency_decision")
            decision = (
                SufficiencyDecision.model_validate(raw_dec)
                if raw_dec is not None
                else SufficiencyDecision(
                    status="DATA_QUALITY_FAILURE",
                    modalities_present=list(state.get("available_modalities", [])),
                    supporting_signal_count=0,
                    contradiction_count=0,
                    reasons=list(state.get("errors", [])) or ["workflow_aborted_before_gate"],
                )
            )
            update["sufficiency_decision"] = decision.model_copy(
                update={"status": "INSUFFICIENT_EVIDENCE", "reasons": [*decision.reasons, reason]}
            ).model_dump(mode="json")
            update["abstention_status"] = "INSUFFICIENT_EVIDENCE"
            update["abstention_reason"] = reason
        return update

    def report_builder(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        return {
            "report": compose_report(state).model_dump(mode="json"),
            "node_timings": _timed(state, "report_builder", t0),
        }

    def persist_result(state: InvestigationState) -> dict[str, Any]:
        t0 = time.perf_counter()
        if persist_callback is not None and state.get("report"):
            persist_callback(state["report"])
        return {"node_timings": _timed(state, "persist_result", t0)}

    def _route_after_gate(state: InvestigationState) -> str:
        status = str(state.get("abstention_status", "INSUFFICIENT_EVIDENCE"))
        retries = int(state.get("retrieval_retries", 0))
        max_retries = int(state.get("max_retrieval_retries", 1))
        has_docs = bool(state.get("retrieved_runbooks")) or bool(state.get("retrieved_incidents"))
        if (
            status == "LOW_CONFIDENCE"
            and not has_docs
            and (runbook_index is not None or historical_index is not None)
            and retries < max_retries
        ):
            return "retry"
        if state.get("require_human_review", False) or status in (
            "CONFLICTING_EVIDENCE",
            "DATA_QUALITY_FAILURE",
        ):
            return "human_review"
        return "report"

    graph = StateGraph(InvestigationState)
    graph.add_node("intake_validate", _traced("intake_validate", intake_validate))
    graph.add_node("resolve_window", _traced("resolve_window", resolve_window))
    graph.add_node("load_telemetry", _traced("load_telemetry", load_telemetry))
    graph.add_node("quality_check", _traced("quality_check", quality_check))
    graph.add_node("metric_analysis", _traced("metric_analysis", metric_analysis))
    graph.add_node("log_analysis", _traced("log_analysis", log_analysis))
    graph.add_node("trace_analysis", _traced("trace_analysis", trace_analysis))
    graph.add_node("align_timeline", _traced("align_timeline", align_timeline))
    graph.add_node("topology_analysis", _traced("topology_analysis", topology_analysis))
    graph.add_node("root_cause_ranker", _traced("root_cause_ranker", root_cause_ranker))
    graph.add_node("historical_retrieval", _traced("historical_retrieval", historical_retrieval))
    graph.add_node("runbook_retrieval", _traced("runbook_retrieval", runbook_retrieval))
    graph.add_node("hypothesis_builder", _traced("hypothesis_builder", hypothesis_builder))
    graph.add_node("evidence_verifier", _traced("evidence_verifier", evidence_verifier))
    graph.add_node("sufficiency_gate", _traced("sufficiency_gate", sufficiency_gate))
    graph.add_node(
        "bounded_retrieval_retry", _traced("bounded_retrieval_retry", bounded_retrieval_retry)
    )
    graph.add_node("human_review", _traced("human_review", human_review))
    graph.add_node("report_builder", _traced("report_builder", report_builder))
    graph.add_node("persist_result", _traced("persist_result", persist_result))

    graph.add_edge(START, "intake_validate")
    graph.add_edge("intake_validate", "resolve_window")
    graph.add_edge("resolve_window", "load_telemetry")
    graph.add_edge("load_telemetry", "quality_check")
    graph.add_edge("quality_check", "metric_analysis")
    graph.add_edge("metric_analysis", "log_analysis")
    graph.add_edge("log_analysis", "trace_analysis")
    graph.add_edge("trace_analysis", "align_timeline")
    graph.add_edge("align_timeline", "topology_analysis")
    graph.add_edge("topology_analysis", "root_cause_ranker")
    graph.add_edge("root_cause_ranker", "historical_retrieval")
    graph.add_edge("historical_retrieval", "runbook_retrieval")
    graph.add_edge("runbook_retrieval", "hypothesis_builder")
    graph.add_edge("hypothesis_builder", "evidence_verifier")
    graph.add_edge("evidence_verifier", "sufficiency_gate")
    graph.add_conditional_edges(
        "sufficiency_gate",
        _route_after_gate,
        {
            "retry": "bounded_retrieval_retry",
            "human_review": "human_review",
            "report": "report_builder",
        },
    )
    graph.add_edge("bounded_retrieval_retry", "runbook_retrieval")
    graph.add_edge("human_review", "report_builder")
    graph.add_edge("report_builder", "persist_result")
    graph.add_edge("persist_result", END)

    return graph.compile(checkpointer=saver)
