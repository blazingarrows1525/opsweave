"""Unit tests for M2 log analysis, M3 trace analysis, and claim verification/abstention."""

from __future__ import annotations

import pandas as pd

from opsweave.logs.analyzer import analyze_case_logs
from opsweave.schemas.multimodal import EvidenceItem
from opsweave.traces.analyzer import analyze_case_traces
from opsweave.verification.verifier import evaluate_evidence_sufficiency, verify_claim


def test_trace_analyzer_aliases_self_time_and_null_status() -> None:
    inj = 1_705_354_000
    rows = []
    # Normal: frontendservice calls currencyservice; both fast
    for i in range(5):
        ts_us = (inj - 10 + i) * 1_000_000
        rows.append(
            {
                "traceID": f"tn{i}",
                "spanID": f"fe_n{i}",
                "serviceName": "frontendservice",
                "parentSpanID": None,
                "startTime": ts_us,
                "duration": 2000,
                "statusCode": pd.NA,  # HTTP edge span - must NOT count as error
            }
        )
        rows.append(
            {
                "traceID": f"tn{i}",
                "spanID": f"cs_n{i}",
                "serviceName": "currencyservice",
                "parentSpanID": f"fe_n{i}",
                "startTime": ts_us + 200,
                "duration": 1000,
                "statusCode": 0,
            }
        )
    # Faulty: currencyservice stalls for 50ms -> frontend total stalls too, self-time stays low!
    for i in range(5):
        ts_us = (inj + 1 + i) * 1_000_000
        rows.append(
            {
                "traceID": f"tf{i}",
                "spanID": f"fe_f{i}",
                "serviceName": "frontendservice",
                "parentSpanID": None,
                "startTime": ts_us,
                "duration": 51000,
                "statusCode": pd.NA,
            }
        )
        rows.append(
            {
                "traceID": f"tf{i}",
                "spanID": f"cs_f{i}",
                "serviceName": "currencyservice",
                "parentSpanID": f"fe_f{i}",
                "startTime": ts_us + 200,
                "duration": 50000,
                "statusCode": 0,
            }
        )
    df = pd.DataFrame(rows)
    res = analyze_case_traces(
        df,
        incident_id="RE2-OB:synth",
        system_id="ob",
        inject_time_s=inj,
        source_case_id="synth",
        all_candidate_service_ids=["ob:frontend", "ob:currencyservice", "ob:adservice"],
    )
    assert res.null_status_spans == 10
    assert len(res.observed_edges) == 1
    edge = res.observed_edges[0]
    assert edge.caller_service_id == "ob:frontend"
    assert edge.callee_service_id == "ob:currencyservice"
    assert edge.edge_semantics == "observed_call"

    sf = res.service_features.set_index("candidate_service_id")
    assert sf.loc["ob:frontend", "trace_error_rate_faulty"] == 0.0
    assert sf.loc["ob:adservice", "has_traces"] == 0.0
    # Self-time log ratio must cleanly pinpoint currencyservice over frontend!
    assert (
        sf.loc["ob:currencyservice", "trace_self_p95_log_ratio"]
        > sf.loc["ob:frontend", "trace_self_p95_log_ratio"]
    )


def test_log_analyzer_redacts_and_detects_novel_templates() -> None:
    inj = 1_705_354_000
    rows = []
    for i in range(20):
        rows.append(
            {
                "timestamp": inj - 20 + i,
                "container_name": "cartservice",
                "message": f"GetCartAsync userId=02fb6ed1-5054-4af2-a1d7-0fdd387b89a{i % 10}",
            }
        )
    for i in range(10):
        rows.append(
            {
                "timestamp": inj + i,
                "container_name": "cartservice",
                "message": "redis connection timeout after 500ms",
            }
        )
    res = analyze_case_logs(
        pd.DataFrame(rows),
        incident_id="RE2-OB:synth",
        system_id="ob",
        inject_time_s=inj,
        all_candidate_service_ids=["ob:cartservice", "ob:productcatalogservice"],
        use_drain3=False,
    )
    sf = res.service_features.set_index("candidate_service_id")
    assert sf.loc["ob:productcatalogservice", "has_logs"] == 0.0
    assert sf.loc["ob:cartservice", "log_unseen_template_ratio"] == 1.0
    assert sf.loc["ob:cartservice", "log_template_jsd"] > 0.9
    assert all("02fb6ed1" not in tpl.template_text for tpl in res.templates)


def test_claim_verifier_and_abstention_policy() -> None:
    ev = EvidenceItem(
        evidence_id="ev:1",
        incident_id="INC:1",
        evidence_type="metric_anomaly",
        source_uri="case/metrics.parquet",
        exact_locator="cartservice_cpu",
        service_ids=["ob:cartservice"],
        summary="CUSUM peak 18.4",
    )
    ok = verify_claim(
        claim_id="c1",
        claim_text="cartservice CPU spiked",
        claim_kind="observation",
        cited_evidence_ids=["ev:1"],
        evidence_index={"ev:1": ev},
        expected_service_id="ob:cartservice",
    )
    assert ok.supported is True

    bad = verify_claim(
        claim_id="c2",
        claim_text="invented evidence",
        claim_kind="observation",
        cited_evidence_ids=["ev:fake"],
        evidence_index={"ev:1": ev},
    )
    assert bad.supported is False
    assert bad.unresolved_evidence_ids == ["ev:fake"]

    assert (
        evaluate_evidence_sufficiency(
            ranked_candidates=[("ob:a", 0.9), ("ob:b", 0.85)],
            modalities_present=["metrics"],
            supporting_signal_count=1,
            contradiction_count=0,
        ).status
        == "LOW_CONFIDENCE"
    )
    assert (
        evaluate_evidence_sufficiency(
            ranked_candidates=[("ob:a", 0.9), ("ob:b", 0.2)],
            modalities_present=["metrics"],
            supporting_signal_count=1,
            contradiction_count=1,
        ).status
        == "CONFLICTING_EVIDENCE"
    )
    assert (
        evaluate_evidence_sufficiency(
            ranked_candidates=[("ob:a", 0.9), ("ob:b", 0.2)],
            modalities_present=["metrics", "traces"],
            supporting_signal_count=2,
            contradiction_count=0,
        ).status
        == "SUPPORTED_HYPOTHESIS"
    )
