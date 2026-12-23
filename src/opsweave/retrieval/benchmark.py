"""Deterministic retrieval benchmark evaluator (Recall@K, Precision@K, MRR, nDCG@K)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from opsweave.retrieval.hybrid import HybridKnowledgeIndex


def evaluate_retrieval_benchmark(
    index: HybridKnowledgeIndex,
    benchmark_path: Path,
    *,
    top_k: int = 5,
) -> dict[str, object]:
    """Compare bm25_lexical, tfidf_cosine, and rrf_hybrid on curated SRE queries."""
    spec = json.loads(benchmark_path.read_text(encoding="utf-8"))
    queries: list[dict[str, object]] = list(spec["queries"])
    methods = ("bm25_lexical", "tfidf_cosine", "rrf_hybrid")
    summary: dict[str, object] = {}

    for method in methods:
        rec1: list[float] = []
        rec3: list[float] = []
        rec5: list[float] = []
        mrrs: list[float] = []
        ndcg5: list[float] = []
        filter_ok = 0
        filter_total = 0
        unans_ok = 0
        unans_total = 0

        for q in queries:
            q_text = str(q["query"])
            expected_docs = set(str(x) for x in q.get("expected_doc_ids", []))  # type: ignore[attr-defined]
            req_tag = str(q["required_tag"]) if q.get("required_tag") else None
            is_unanswerable = bool(q.get("unanswerable", False))

            hits = index.search(q_text, top_k=top_k, method=method, required_tag=req_tag)
            hit_docs = [str(h.structured_facts.get("doc_id", "")) for h in hits]

            if req_tag is not None:
                filter_total += 1
                if all(req_tag.lower() in [s.lower() for s in h.service_ids] for h in hits):
                    filter_ok += 1

            if is_unanswerable:
                unans_total += 1
                if not hits or max((h.relevance_score or 0.0) for h in hits) == 0.0:
                    unans_ok += 1
                continue

            if not expected_docs:
                continue

            rec1.append(1.0 if any(d in expected_docs for d in hit_docs[:1]) else 0.0)
            rec3.append(1.0 if any(d in expected_docs for d in hit_docs[:3]) else 0.0)
            rec5.append(1.0 if any(d in expected_docs for d in hit_docs[:5]) else 0.0)

            rr = 0.0
            for rank, d in enumerate(hit_docs, start=1):
                if d in expected_docs:
                    rr = 1.0 / rank
                    break
            mrrs.append(rr)

            seen_rel: set[str] = set()
            dcg = 0.0
            for rank, d in enumerate(hit_docs[:5], start=1):
                if d in expected_docs and d not in seen_rel:
                    dcg += 1.0 / math.log2(rank + 1.0)
                    seen_rel.add(d)
            ideal_n = min(len(expected_docs), 5)
            idcg = sum(1.0 / math.log2(rank + 1.0) for rank in range(1, ideal_n + 1))
            ndcg5.append(dcg / idcg if idcg > 0 else 0.0)

        summary[method] = {
            "answerable_queries": len(mrrs),
            "recall_at_1": round(float(np.mean(rec1)), 4) if rec1 else 0.0,
            "recall_at_3": round(float(np.mean(rec3)), 4) if rec3 else 0.0,
            "recall_at_5": round(float(np.mean(rec5)), 4) if rec5 else 0.0,
            "mrr": round(float(np.mean(mrrs)), 4) if mrrs else 0.0,
            "ndcg_at_5": round(float(np.mean(ndcg5)), 4) if ndcg5 else 0.0,
            "filter_accuracy": round(filter_ok / filter_total, 4) if filter_total else None,
            "unanswerable_empty_rate": round(unans_ok / unans_total, 4) if unans_total else None,
        }

    return {
        "benchmark_id": spec.get("benchmark_id", "unknown"),
        "chunk_count": index.chunk_count,
        "methods": summary,
    }
