"""Phase 6 temporal service dependency graph built on NetworkX and TraceEdgeSummary.

All edges preserve explicit provenance and semantics (``edge_semantics="observed_call"``,
``is_causal=False``). Observed call edges MUST NOT be interpreted as proven causation.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

import networkx as nx
import pandas as pd

from opsweave.schemas.multimodal import TraceEdgeSummary


def build_temporal_service_graph(
    edges: Iterable[TraceEdgeSummary],
    *,
    incident_id: str,
    source_dataset: str,
    min_call_count: int = 1,
    as_of_utc: datetime | None = None,
) -> nx.DiGraph:
    """Construct a directed service dependency graph preserving temporal provenance."""
    graph: nx.DiGraph = nx.DiGraph(
        incident_id=incident_id,
        source_dataset=source_dataset,
        is_causal=False,
    )
    for edge in edges:
        total_calls = edge.normal_call_count + edge.faulty_call_count
        if total_calls < min_call_count:
            continue
        if as_of_utc is not None and edge.window_start_utc > as_of_utc:
            continue
        graph.add_edge(
            edge.caller_service_id,
            edge.callee_service_id,
            edge_semantics=edge.edge_semantics,
            is_causal=False,
            window_start_utc=edge.window_start_utc.isoformat(),
            window_end_utc=edge.window_end_utc.isoformat(),
            normal_call_count=edge.normal_call_count,
            faulty_call_count=edge.faulty_call_count,
            normal_p95_duration_us=edge.normal_p95_duration_us,
            faulty_p95_duration_us=edge.faulty_p95_duration_us,
            normal_error_count=edge.normal_error_count,
            faulty_error_count=edge.faulty_error_count,
            source_ref=edge.source_ref,
            provenance_method=edge.provenance_method,
        )
    return graph


def extract_anomaly_subgraph(
    graph: nx.DiGraph,
    seed_nodes: Iterable[str],
    *,
    hops: int = 1,
) -> nx.DiGraph:
    """Extract an undirected-neighbourhood subgraph around anomalous services."""
    visited: set[str] = {n for n in seed_nodes if n in graph}
    frontier = set(visited)
    for _ in range(max(0, hops)):
        nxt: set[str] = set()
        for node in frontier:
            nxt.update(graph.predecessors(node))
            nxt.update(graph.successors(node))
        nxt -= visited
        visited.update(nxt)
        frontier = nxt
    return graph.subgraph(visited).copy()


def extract_graph_features(
    graph: nx.DiGraph,
    candidate_ids: list[str],
    anomaly_scores: dict[str, float],
    *,
    incident_id: str,
    anomaly_threshold: float = 1.0,
) -> pd.DataFrame:
    """Compute topology and upstream/downstream propagation features per candidate."""
    if graph.number_of_nodes() > 0:
        pr: dict[str, float] = nx.pagerank(graph, alpha=0.85, weight="faulty_call_count")
        bw: dict[str, float] = nx.betweenness_centrality(graph, normalized=True)
    else:
        pr = {}
        bw = {}

    rows: list[dict[str, float | str]] = []
    for svc_id in sorted(candidate_ids):
        in_deg = int(graph.in_degree(svc_id)) if svc_id in graph else 0
        out_deg = int(graph.out_degree(svc_id)) if svc_id in graph else 0
        upstream = list(graph.predecessors(svc_id)) if svc_id in graph else []
        downstream = list(graph.successors(svc_id)) if svc_id in graph else []
        up_scores = [anomaly_scores.get(u, 0.0) for u in upstream]
        dn_scores = [anomaly_scores.get(d, 0.0) for d in downstream]
        dn_anom_cnt = sum(1 for s in dn_scores if s >= anomaly_threshold)
        self_anom = anomaly_scores.get(svc_id, 0.0) >= anomaly_threshold
        rows.append(
            {
                "incident_id": incident_id,
                "candidate_service_id": svc_id,
                "graph_in_degree": float(in_deg),
                "graph_out_degree": float(out_deg),
                "graph_pagerank": float(pr.get(svc_id, 0.0)),
                "graph_betweenness": float(bw.get(svc_id, 0.0)),
                "graph_upstream_anom_max": max(up_scores, default=0.0),
                "graph_downstream_anom_max": max(dn_scores, default=0.0),
                "graph_downstream_anom_count": float(dn_anom_cnt),
                "graph_is_deepest_anomaly": 1.0 if (self_anom and dn_anom_cnt == 0) else 0.0,
            }
        )
    return pd.DataFrame(rows)


def graph_edge_records(graph: nx.DiGraph) -> list[dict[str, object]]:
    """Serialize directed graph edges with full provenance for persistence/API/UI."""
    return [
        {"caller_service_id": str(u), "callee_service_id": str(v), **dict(data)}
        for u, v, data in sorted(graph.edges(data=True))
    ]
