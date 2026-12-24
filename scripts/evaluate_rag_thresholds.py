"""Calibrate minimum BM25 & TF-IDF floors for HybridKnowledgeIndex unanswerable suppression."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from opsweave.retrieval.hybrid import HybridKnowledgeIndex, build_runbook_index
from opsweave.retrieval.postmortems import load_postmortem_chunks

BENCHMARKS = (
    ("runbooks_v2", Path("tests/evaluation/retrieval_benchmark.json")),
    ("runbooks_v3_paraphrase", Path("tests/evaluation/retrieval_benchmark_v3.json")),
    ("postmortems_v1", Path("tests/evaluation/postmortem_retrieval_benchmark.json")),
)


def _score_grid(
    index: HybridKnowledgeIndex, bench_path: Path, min_bm25: float, min_tfidf: float
) -> dict[str, Any]:
    spec = json.loads(bench_path.read_text(encoding="utf-8"))
    queries = list(spec["queries"])
    out: dict[str, Any] = {}
    for method in ("bm25_lexical", "tfidf_cosine", "rrf_hybrid"):
        r1: list[float] = []
        r3: list[float] = []
        un_ok = 0
        un_tot = 0
        for q in queries:
            q_text = str(q["query"])
            exp = {str(x) for x in q.get("expected_doc_ids", [])}
            req_tag = str(q["required_tag"]) if q.get("required_tag") else None
            is_un = bool(q.get("unanswerable", False))
            hits = index.search(
                q_text,
                top_k=5,
                method=method,
                required_tag=req_tag,
                min_bm25_score=min_bm25,
                min_tfidf_score=min_tfidf,
            )
            docs = [str(h.structured_facts.get("doc_id", "")) for h in hits]
            if is_un:
                un_tot += 1
                if not hits:
                    un_ok += 1
            elif exp:
                r1.append(1.0 if any(d in exp for d in docs[:1]) else 0.0)
                r3.append(1.0 if any(d in exp for d in docs[:3]) else 0.0)
        out[method] = {
            "recall_at_1": round(float(np.mean(r1)), 4) if r1 else 0.0,
            "recall_at_3": round(float(np.mean(r3)), 4) if r3 else 0.0,
            "unanswerable_empty_rate": round(un_ok / un_tot, 4) if un_tot else 0.0,
        }
    return out


def main() -> None:
    rb = build_runbook_index(Path("docs/runbooks"))
    pm = load_postmortem_chunks([Path("docs/postmortems")])
    combined = HybridKnowledgeIndex([*rb.chunks, *pm])

    # Inspect raw top-1 BM25 and TF-IDF score distributions on answerable vs unanswerable
    raw_rows: dict[str, dict[str, list[float]]] = {}
    for name, bpath in BENCHMARKS:
        spec = json.loads(bpath.read_text(encoding="utf-8"))
        ans_b, un_b, ans_t, un_t = [], [], [], []
        allowed = combined._allowed_indices()
        for q in spec["queries"]:
            qt = str(q["query"])
            bm = max(combined._bm25_scores(qt, allowed).values(), default=0.0)
            tf = max(combined._tfidf_scores(qt, allowed).values(), default=0.0)
            if q.get("unanswerable"):
                un_b.append(round(bm, 4))
                un_t.append(round(tf, 4))
            else:
                ans_b.append(round(bm, 4))
                ans_t.append(round(tf, 4))
        raw_rows[name] = {
            "ans_bm25_min": [min(ans_b)],
            "unans_bm25_max": [max(un_b)],
            "ans_tfidf_min": [min(ans_t)],
            "unans_tfidf_max": [max(un_t)],
            "ans_bm25_p10": [round(float(np.quantile(ans_b, 0.1)), 4)],
            "ans_tfidf_p10": [round(float(np.quantile(ans_t, 0.1)), 4)],
        }
    print("=== RAW SCORE DISTRIBUTIONS ===")
    print(json.dumps(raw_rows, indent=2))

    # Sweep principled floors (combined corpus: 31 runbook + 20 postmortem = 51 chunks)
    grid: list[dict[str, Any]] = []
    for mb in (0.0, 2.0, 3.0, 4.0, 4.5, 5.0):
        for mt in (0.0, 0.08, 0.10, 0.12, 0.15, 0.18):
            res = {name: _score_grid(combined, bpath, mb, mt) for name, bpath in BENCHMARKS}
            v2_rrf = res["runbooks_v2"]["rrf_hybrid"]
            pm_rrf = res["postmortems_v1"]["rrf_hybrid"]
            v3_rrf = res["runbooks_v3_paraphrase"]["rrf_hybrid"]
            grid.append({"min_bm25": mb, "min_tfidf": mt, "benchmarks": res})
            if v2_rrf["recall_at_1"] == 1.0 and pm_rrf["recall_at_1"] == 1.0:
                print(
                    f"bm25>={mb:.1f} tfidf>={mt:.2f} | "
                    f"v2(R1={v2_rrf['recall_at_1']},un={v2_rrf['unanswerable_empty_rate']}) | "
                    f"v3(R1={v3_rrf['recall_at_1']},R3={v3_rrf['recall_at_3']},"
                    f"un={v3_rrf['unanswerable_empty_rate']}) | "
                    f"pm(R1={pm_rrf['recall_at_1']},un={pm_rrf['unanswerable_empty_rate']})"
                )

    out = {
        "experiment_id": "exp_rag_threshold_calibration_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "docs/runbooks + docs/postmortems (51 chunks)",
        "incident_count": 51,
        "raw_score_distributions": raw_rows,
        "grid": grid,
    }
    dest = Path("experiments/retrieval/rag_threshold_calibration_v1/results.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
