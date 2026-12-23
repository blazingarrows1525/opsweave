"""CLI: benchmark embedded Qdrant + all-MiniLM-L6-v2 vs BM25/TF-IDF/RRF on v3 & E7."""

from __future__ import annotations

import json
import math
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from opsweave.retrieval.dense_qdrant import DenseQdrantIndex, fuse_rrf
from opsweave.retrieval.historical import (
    build_historical_incident_chunks,
    extract_unsupervised_anomaly_signature,
)
from opsweave.retrieval.hybrid import HybridKnowledgeIndex, chunk_markdown_runbook


def _metrics_for_hits(
    queries: list[dict[str, object]],
    hits_by_q: list[list[object]],
) -> dict[str, object]:
    rec1: list[float] = []
    rec3: list[float] = []
    mrrs: list[float] = []
    ndcg5: list[float] = []
    p_rec1: list[float] = []
    p_mrr: list[float] = []
    unans_ok = 0
    unans_tot = 0
    for q, hits in zip(queries, hits_by_q, strict=True):
        hit_docs = [str(getattr(h, "structured_facts", {}).get("doc_id", "")) for h in hits]
        if bool(q.get("unanswerable", False)):
            unans_tot += 1
            if not hits:
                unans_ok += 1
            continue
        expected = {str(x) for x in q.get("expected_doc_ids", [])}  # type: ignore[attr-defined]
        if not expected:
            continue
        r1 = 1.0 if any(d in expected for d in hit_docs[:1]) else 0.0
        r3 = 1.0 if any(d in expected for d in hit_docs[:3]) else 0.0
        rr = 0.0
        for rank, d in enumerate(hit_docs, start=1):
            if d in expected:
                rr = 1.0 / rank
                break
        seen: set[str] = set()
        dcg = 0.0
        for rank, d in enumerate(hit_docs[:5], start=1):
            if d in expected and d not in seen:
                dcg += 1.0 / math.log2(rank + 1.0)
                seen.add(d)
        idcg = sum(1.0 / math.log2(r + 1.0) for r in range(1, min(len(expected), 5) + 1))
        rec1.append(r1)
        rec3.append(r3)
        mrrs.append(rr)
        ndcg5.append(dcg / idcg if idcg > 0 else 0.0)
        if bool(q.get("paraphrase", False)):
            p_rec1.append(r1)
            p_mrr.append(rr)
    return {
        "answerable_n": len(mrrs),
        "recall_at_1": round(float(np.mean(rec1)), 4),
        "recall_at_3": round(float(np.mean(rec3)), 4),
        "mrr": round(float(np.mean(mrrs)), 4),
        "ndcg_at_5": round(float(np.mean(ndcg5)), 4),
        "paraphrase_recall_at_1": round(float(np.mean(p_rec1)), 4) if p_rec1 else None,
        "paraphrase_mrr": round(float(np.mean(p_mrr)), 4) if p_mrr else None,
        "unanswerable_empty_rate": round(unans_ok / unans_tot, 4) if unans_tot else None,
    }


def main() -> None:
    t0 = time.perf_counter()
    rb_chunks = [
        c for md in sorted(Path("docs/runbooks").glob("*.md")) for c in chunk_markdown_runbook(md)
    ]
    spec = json.loads(
        Path("tests/evaluation/retrieval_benchmark_v3.json").read_text(encoding="utf-8")
    )
    queries: list[dict[str, object]] = list(spec["queries"])

    lex_idx = HybridKnowledgeIndex(rb_chunks)
    dense_idx = DenseQdrantIndex(rb_chunks, storage_path="data/interim/qdrant_runbooks")

    # Measure raw cosine score separation on v3 (report honestly — no overfitting threshold!)
    hits_bm25 = [
        lex_idx.search(
            str(q["query"]),
            top_k=5,
            method="bm25_lexical",
            required_tag=str(q["required_tag"]) if q.get("required_tag") else None,
        )
        for q in queries
    ]
    hits_tfidf = [
        lex_idx.search(
            str(q["query"]),
            top_k=5,
            method="tfidf_cosine",
            required_tag=str(q["required_tag"]) if q.get("required_tag") else None,
        )
        for q in queries
    ]
    hits_lex_rrf = [
        lex_idx.search(
            str(q["query"]),
            top_k=5,
            method="rrf_hybrid",
            required_tag=str(q["required_tag"]) if q.get("required_tag") else None,
        )
        for q in queries
    ]
    hits_dense_raw = [
        dense_idx.search(
            str(q["query"]),
            top_k=5,
            required_tag=str(q["required_tag"]) if q.get("required_tag") else None,
            min_cosine_score=0.0,
        )
        for q in queries
    ]
    hits_dense_thr30 = [
        dense_idx.search(
            str(q["query"]),
            top_k=5,
            required_tag=str(q["required_tag"]) if q.get("required_tag") else None,
            min_cosine_score=0.30,
        )
        for q in queries
    ]
    hits_rrf_both = [
        fuse_rrf(lx, dn, top_k=5) for lx, dn in zip(hits_lex_rrf, hits_dense_thr30, strict=True)
    ]

    # E7 historical retrieval: embed all 90 RE2-OB chunks ONCE, then filter _event_group in-query!
    feats_df = pd.read_parquet("experiments/fusion/re2ob_full_v1/multimodal_features.parquet")
    all_inc_ids = set(feats_df["incident_id"].astype(str).unique().tolist())
    h_chunks = build_historical_incident_chunks(
        feats_df, allowed_incident_ids=all_inc_ids, dataset_version="re2ob_full_v1"
    )
    h_dense = DenseQdrantIndex(
        h_chunks, collection_name="opsweave_hist_re2ob", storage_path=":memory:"
    )
    h_lex = HybridKnowledgeIndex(h_chunks)

    all_meta = feats_df[feats_df["_label"] == 1][
        ["incident_id", "candidate_service_id", "_fault", "_event_group"]
    ].drop_duplicates()
    grp_by_inc = dict(
        zip(all_meta["incident_id"].astype(str), all_meta["_event_group"].astype(str), strict=True)
    )
    e7_dense_h1: list[float] = []
    e7_dense_h3: list[float] = []
    e7_rrf_h1: list[float] = []
    e7_rrf_h3: list[float] = []
    for row in all_meta.to_dict(orient="records"):
        inc = str(row["incident_id"])
        grp = str(row["_event_group"])
        fault = str(row["_fault"]).lower()
        g = feats_df[feats_df["incident_id"] == inc]
        q_sig = " ".join(extract_unsupervised_anomaly_signature(g))
        d_raw = h_dense.search(q_sig, top_k=12, source_type="historical_incident")
        d_filt = [
            h for h in d_raw if grp_by_inc.get(str(h.structured_facts.get("doc_id", "")), "") != grp
        ][:3]
        l_raw = h_lex.search(
            q_sig, top_k=12, method="rrf_hybrid", source_type="historical_incident"
        )
        l_filt = [
            h for h in l_raw if grp_by_inc.get(str(h.structured_facts.get("doc_id", "")), "") != grp
        ][:3]
        f_filt = fuse_rrf(l_filt, d_filt, top_k=3)
        dt = [h.summary.lower() for h in d_filt]
        ft = [h.summary.lower() for h in f_filt]
        e7_dense_h1.append(1.0 if (dt and f"fault={fault}" in dt[0]) else 0.0)
        e7_dense_h3.append(1.0 if any(f"fault={fault}" in t for t in dt) else 0.0)
        e7_rrf_h1.append(1.0 if (ft and f"fault={fault}" in ft[0]) else 0.0)
        e7_rrf_h3.append(1.0 if any(f"fault={fault}" in t for t in ft) else 0.0)

    ans_max_cos = [
        float(h[0].relevance_score or 0.0)
        for q, h in zip(queries, hits_dense_raw, strict=True)
        if not q.get("unanswerable") and h
    ]
    unans_max_cos = [
        float(h[0].relevance_score or 0.0)
        for q, h in zip(queries, hits_dense_raw, strict=True)
        if q.get("unanswerable") and h
    ]

    report: dict[str, object] = {
        "experiment_id": "exp_dense_qdrant_minilm_rag_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "docs/runbooks+RE2-OB",
        "incident_count": 90,
        "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
        "vector_dim": dense_idx.vector_dim,
        "device": dense_idx.device,
        "qdrant_mode": "embedded_local_disk_no_docker",
        "qdrant_collection_path": "data/interim/qdrant_runbooks",
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        "cosine_separation_diagnostic": {
            "answerable_min_top1": round(min(ans_max_cos), 4) if ans_max_cos else None,
            "answerable_median_top1": round(float(np.median(ans_max_cos)), 4)
            if ans_max_cos
            else None,
            "unanswerable_max_top1": round(max(unans_max_cos), 4) if unans_max_cos else None,
            "unanswerable_median_top1": round(float(np.median(unans_max_cos)), 4)
            if unans_max_cos
            else None,
        },
        "runbook_v3_comparison": {
            "bm25_lexical": _metrics_for_hits(queries, hits_bm25),  # type: ignore[arg-type]
            "tfidf_cosine": _metrics_for_hits(queries, hits_tfidf),  # type: ignore[arg-type]
            "rrf_lexical": _metrics_for_hits(queries, hits_lex_rrf),  # type: ignore[arg-type]
            "qdrant_dense_raw": _metrics_for_hits(queries, hits_dense_raw),  # type: ignore[arg-type]
            "qdrant_dense_cos030": _metrics_for_hits(queries, hits_dense_thr30),  # type: ignore[arg-type]
            "rrf_bm25_qdrant_dense": _metrics_for_hits(queries, hits_rrf_both),  # type: ignore[arg-type]
        },
        "E7c_historical_signature_comparison": {
            "qdrant_dense_only": {
                "same_fault_hit_at_1": round(float(np.mean(e7_dense_h1)), 4),
                "same_fault_hit_at_3": round(float(np.mean(e7_dense_h3)), 4),
            },
            "rrf_bm25_qdrant_dense": {
                "same_fault_hit_at_1": round(float(np.mean(e7_rrf_h1)), 4),
                "same_fault_hit_at_3": round(float(np.mean(e7_rrf_h3)), 4),
            },
        },
    }
    dense_idx.close()
    h_dense.close()
    out_p = Path("experiments/retrieval/dense_qdrant_v1/results.json")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
