"""Unit tests for Phase 6 NetworkX temporal service dependency graph."""

from __future__ import annotations

from datetime import UTC, datetime

from opsweave.graph.service_graph import (
    build_temporal_service_graph,
    extract_anomaly_subgraph,
    extract_graph_features,
    graph_edge_records,
)
from opsweave.schemas.multimodal import TraceEdgeSummary


def test_temporal_graph_provenance_filtering_and_cycles() -> None:
    t0 = datetime(2024, 1, 15, 21, 24, tzinfo=UTC)
    t1 = datetime(2024, 1, 15, 21, 48, tzinfo=UTC)
    t_future = datetime(2024, 1, 16, 0, 0, tzinfo=UTC)
    edges = [
        TraceEdgeSummary(
            caller_service_id="ob:frontend",
            callee_service_id="ob:checkoutservice",
            window_start_utc=t0,
            window_end_utc=t1,
            normal_call_count=10,
            faulty_call_count=12,
            normal_p95_duration_us=1000.0,
            faulty_p95_duration_us=9000.0,
            normal_error_count=0,
            faulty_error_count=3,
            source_ref="case/traces.parquet#edge=fe->co",
        ),
        TraceEdgeSummary(
            caller_service_id="ob:checkoutservice",
            callee_service_id="ob:frontend",
            window_start_utc=t_future,
            window_end_utc=t_future,
            normal_call_count=1,
            faulty_call_count=1,
            normal_error_count=0,
            faulty_error_count=0,
            source_ref="future/traces.parquet#edge=co->fe",
        ),
    ]
    g_now = build_temporal_service_graph(
        edges, incident_id="RE2-OB:1", source_dataset="RE2-OB", as_of_utc=t1
    )
    assert g_now.number_of_edges() == 1
    assert g_now.edges["ob:frontend", "ob:checkoutservice"]["is_causal"] is False
    recs = graph_edge_records(g_now)
    assert recs[0]["edge_semantics"] == "observed_call"

    sub = extract_anomaly_subgraph(g_now, ["ob:checkoutservice"], hops=1)
    assert set(sub.nodes()) == {"ob:frontend", "ob:checkoutservice"}

    gf = extract_graph_features(
        g_now,
        ["ob:frontend", "ob:checkoutservice"],
        {"ob:frontend": 2.0, "ob:checkoutservice": 5.0},
        incident_id="RE2-OB:1",
    )
    row_co = gf[gf["candidate_service_id"] == "ob:checkoutservice"].iloc[0]
    row_fe = gf[gf["candidate_service_id"] == "ob:frontend"].iloc[0]
    assert row_co["graph_is_deepest_anomaly"] == 1.0
    assert row_fe["graph_is_deepest_anomaly"] == 0.0
