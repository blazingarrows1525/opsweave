# Experiment Report — Milestone 3: Phase 7–8 Hybrid RAG, LangGraph Agent & Verifier Gates

- **Experiment ID:** `exp_phase7_phase8_rag_langgraph_verifier_v1`
- **Generated:** `2026-12-23T00:05:12.365670Z` (`runtime_seconds = 22.89 s`, CPU-only deterministic synthesis)
- **Source Features:** `experiments/fusion/re2ob_full_v1/multimodal_features.parquet` (`90` real `RE2-OB` cases)
- **Source Artefact:** `experiments/retrieval/phase7_8_eval_v1/results.json` (SHA-256: `3513e6dea218ec55dbf415e84ae28cf27189fa5565b96260e0b06c0b3077fb90`)

## 1. Runbook Hybrid Retrieval Benchmark (`31` Chunks, `12` Answerable + `2` Unanswerable)

| Method | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@5 (doc-dedup) | Filter Accuracy | Unanswerable Empty Rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| `bm25_lexical` | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.5000 |
| `tfidf_cosine` | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.5000 |
| `rrf_hybrid` | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.5000 |

> **Honest note:** Corpus size is `31` curated chunks across `8` OpsWeave runbooks; `1.0` ranking metrics reflect exact terminology coverage on a small clean corpus, NOT open-domain enterprise RAG accuracy. Unanswerable empty-return rate is `0.50` (`1/2`), meaning lexical overlap can still pull one tangential chunk on unanswerable queries — motivation for dense bi-encoder embeddings + score-threshold calibration in future work (`Qdrant` + compact sentence-transformers: `NOT_MEASURED`).

> **Bug caught & fixed during evaluation:** An earlier run reported `ndcg_at_5 = 2.2408` (> 1.0) because multiple chunks sharing a single `doc_id` were each credited in DCG. Fixed in `src/opsweave/retrieval/benchmark.py` via `seen_rel: set[str]` deduplication and locked by a `0.0 <= ndcg_at_5 <= 1.0` unit assertion.

## 2. E7 — Historical Incident Retrieval (Group-Excluded Leave-One-Event-Out, `n = 90`)

| Metric | Value | Interpretation |
|---|---:|---|
| `same_fault_hit_at_1` | **0.0000** | Honest baseline result — query used service names only while `_event_group` excluded same-event fault repetitions |
| `same_fault_hit_at_3` | **0.0000** | Same root cause: lexical service-only matching cannot distinguish `cpu` vs `mem` vs `disk` on the same service |
| `same_service_hit_at_3` | **0.9889** | Successfully retrieves historical incidents involving the affected microservice (`89/90`) |

> **Next improvement:** Encode metric anomaly signatures (`cpu_spike`, `disk_io`, `latency_p90`, `socket_err`, Drain3 template deltas) into the historical query vector so fault-type retrieval lifts above `0.0`.

## 3. E8 vs E9 — Verifier Hallucination Probe (`77` Claims, `94` Total Refs, `15` Fabricated)

| Setting | Supported Claims | Caught Fake | Resolved Refs | Fake Claim Catch Rate | Unsupported Escape Rate | Citation Resolution Rate |
|---|---:|---:|---:|---:|---:|---:|
| **`E8` (Verifier ON)** | 62 / 77 | **15 / 15** | 79 / 94 | **1.0000** | 0.0000 | 0.8404 |
| `E9` (Verifier OFF) | 77 / 77 | 0 / 15 | 94 / 94 | 0.0000 | **1.0000** | 1.0000 (unverified) |

## 4. Abstention Gate Probes (`4 / 4` Passed)

| Probe ID | Expected Status | Actual Status | Result |
|---|---|---|---|
| `probe:empty` | `DATA_QUALITY_FAILURE` | `DATA_QUALITY_FAILURE` | PASS |
| `probe:low_score` | `INSUFFICIENT_EVIDENCE` | `INSUFFICIENT_EVIDENCE` | PASS |
| `probe:contradict` | `CONFLICTING_EVIDENCE` | `CONFLICTING_EVIDENCE` | PASS |
| `probe:margin` | `LOW_CONFIDENCE` | `LOW_CONFIDENCE` | PASS |

## 5. Selective Coverage–Accuracy Curve (`RE2-OB`, Raw CUSUM Top-1 Margin)

| Min Margin Threshold | Answered Cases | Coverage | Selective Acc@1 |
|---:|---:|---:|---:|
| `>= 0.00` | 90 | 1.0000 | 0.8111 |
| `>= 0.05` | 55 | 0.6111 | 0.9636 |
| **`>= 0.10`** | **47** | **0.5222** | **1.0000** |
| `>= 0.20` | 44 | 0.4889 | 1.0000 |
| `>= 0.35` | 40 | 0.4444 | 1.0000 |
| `>= 0.50` | 30 | 0.3333 | 1.0000 |

- `cusum_top1_margin_ece_diagnostic = 0.188889` — raw CUSUM margins are NOT calibrated probabilities; Platt-calibrated ranker scores (`M4c` / `E6` Platt-LR) must be preferred wherever probabilities drive automated abstention.
