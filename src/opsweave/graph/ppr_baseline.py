"""MicroRCA-style Personalized PageRank (PPR) unsupervised call-graph baseline (M6B).

Propagates initial node anomaly energy over observed, non-causal call edges
(``is_causal=False``). Compares three directions cleanly without labels:
- ``ppr_forward``: caller -> callee (follows downstream blame)
- ``ppr_reverse``: callee -> caller (traces symptom propagation backward)
- ``ppr_undirected``: symmetric diffusion over call neighbourhood
"""

from __future__ import annotations

from typing import Literal

import networkx as nx
import numpy as np
import pandas as pd


def score_case_ppr(
    case_df: pd.DataFrame,
    edges_df: pd.DataFrame,
    *,
    direction: Literal["forward", "reverse", "undirected"] = "forward",
    alpha: float = 0.70,
    use_multimodal_seed: bool = True,
) -> dict[str, float]:
    """Compute unsupervised PPR root-cause ranking scores for one incident window."""
    services = case_df["candidate_service_id"].astype(str).tolist()
    if not services:
        return {}

    # Strictly label-free anomaly personalization vector
    c = np.clip(case_df["cusum_max"].to_numpy(dtype="float64"), 0.0, None)
    seed = c / max(float(c.max()), 1e-6)
    if use_multimodal_seed:
        if "log_template_jsd" in case_df.columns and float(case_df.get("has_logs", 0.0).max()) > 0:
            lj = np.clip(case_df["log_template_jsd"].to_numpy(dtype="float64"), 0.0, None)
            seed = seed + 0.5 * (lj / max(float(lj.max()), 1e-6))
        if (
            "trace_self_p95_log_ratio" in case_df.columns
            and float(case_df.get("has_traces", 0.0).max()) > 0
        ):
            tl = np.clip(case_df["trace_self_p95_log_ratio"].to_numpy(dtype="float64"), 0.0, None)
            seed = seed + 0.5 * (tl / max(float(tl.max()), 1e-6))

    seed_sum = float(seed.sum())
    pers = {
        svc: (float(seed[i]) / seed_sum if seed_sum > 1e-12 else 1.0 / len(services))
        for i, svc in enumerate(services)
    }

    graph: nx.DiGraph[str] | nx.Graph[str] = (
        nx.Graph() if direction == "undirected" else nx.DiGraph()
    )
    graph.add_nodes_from(services)
    svc_set = set(services)
    if not edges_df.empty:
        for row in edges_df.itertuples(index=False):
            u = str(row.caller_service_id)
            v = str(row.callee_service_id)
            if u not in svc_set or v not in svc_set or u == v:
                continue
            w = float(max(1, getattr(row, "faulty_call_count", 1) or 1))
            src, dst = (v, u) if direction == "reverse" else (u, v)
            if graph.has_edge(src, dst):
                graph[src][dst]["weight"] = float(graph[src][dst]["weight"]) + w
            else:
                graph.add_edge(src, dst, weight=w)

    if graph.number_of_edges() == 0:
        return pers

    pr = nx.pagerank(graph, alpha=alpha, personalization=pers, weight="weight", max_iter=200)
    return {svc: float(pr.get(svc, 0.0)) for svc in services}
