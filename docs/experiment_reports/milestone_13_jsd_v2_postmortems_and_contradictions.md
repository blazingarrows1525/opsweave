# Milestone 13 — Sparse-JSD `v2` Challenger, Postmortem RAG Ingestion & Contradiction Calibration

**Date:** 2026-12-24
**Branch:** `feat/v030-jsd-v2-postmortems-contradictions`
**Evidence:**
- `experiments/fusion/m5_prod_oof_v2/results.json`
- `experiments/retrieval/postmortem_rag_v1/results.json`
- `experiments/evaluation/contradiction_calibration_v1/results.json`
- `docs/architecture/decisions/ADR-0012-sparse-jsd-masking-and-advisory-disagreement.md`

## 1. Sparse-Log JSD Saturation Fix & Leak-Free `m5_prod_v2` Challenger

- Updated `analyze_case_logs` (`LOG_FEATURE_VERSION = "logs_v1.2.0"`) with `min_jsd_window_count=10` (default) while preserving `min_jsd_window_count=0` for `v1` reproduction.
- Preserved `artifacts/m5_prod_v1/` unchanged and trained challenger `artifacts/m5_prod_v2/` (`M5C_tri_blend_oof_v2_jsd_min10`) with identical seed, folds, and hyperparameters (`69` shared E6 features).
- Head-to-head (`360` faulty + `360` healthy placebo RE2/RE3 windows):

| Model / Check | `v1` (`min_count=0`) | `v2` (`min_count=10`) | Delta |
|---|---:|---:|---:|
| `M5C_tri_blend` Acc@1 (`360`) | `0.8917` | `0.8972` | `+0.0055` |
| `M5C_tri_blend` `RE2` 5-fold OOF Acc@1 | `0.9333` | `0.9333` | `0.0000` |
| `M5C_tri_blend` `RE3` zero-shot Acc@1 | `0.7667` | `0.7889` | `+0.0222` |
| `M5C_tri_blend` `RE3-TT` Acc@1 | `0.9000` | `0.9667` | `+0.0667` |
| `M5C_tri_blend` `MRR` | `0.9361` | `0.9384` | `+0.0023` |
| `M5C_tri_blend` `ECE-10` | baseline | `-0.000143` | improved |
| `M5C_tri_blend` `Acc@1\|answered` (`ADR-0011`) | `0.9957` | `0.9957` | `0.0000` |
| `M5C_tri_blend` `RE2-SS` / `Acc@3` (tradeoff) | `0.9000` / `0.9861` | `0.8889` / `0.9806` | `-0.0111` / `-0.0055` |
| `E6_lgbm` zero-shot `RE2->RE3` FA (`90`) | `0.0444` (`4/90`) | `0.0444` (`4/90`) | `0.0000` |
| `E6_lgbm` LOSO FA (`360`, tradeoff) | `0.0500` | `0.0528` | `+0.0028` |
| `unsupervised_blend` Acc@1 (`360`) | `0.5778` | `0.5861` | `+0.0083` |
| `unsupervised_blend` `RE2-SS` Acc@1 | `0.5667` | `0.6222` | `+0.0555` |
| `unsupervised_blend` `ADR-0010` FA (`360`) | `0.0111` (`4/360`) | `0.0056` (`2/360`) | `-0.0055` (halved) |
| `unsupervised_blend` `ADR-0010` FA (`RE3`, `90`) | `0.0222` (`2/90`) | `0.0111` (`1/90`) | `-0.0111` (halved) |
| `unsupervised_blend` `Acc@1\|answered` (tradeoff) | `0.6316` | `0.6159` | `-0.0157` |

- `OPSWEAVE_MODEL_BUNDLE` defaults to `auto` (`m5_prod_v2` then `m5_prod_v1`). Explicit `m5_prod_v1` pins prior behavior.

## 2. Phase 7 Closure — Redacted, Injection-Screened Postmortem Ingestion

- Added `src/opsweave/retrieval/postmortems.py` (`MAX_POSTMORTEM_BYTES=65536`, strict `doc_id` regex preventing path traversal, secret redaction before disk write, `trust_level="untrusted_document"`, **whole-document quarantine** when any section triggers prompt-injection detection).
- Added 4 honestly labelled **benchmark-derived** lab postmortems under `docs/postmortems/` (`20` chunks, clearly marked not production outages).
- Added `POST /api/v1/knowledge/postmortems` (`analyst` RBAC, audited), round-robin unfiltered merge in `search_knowledge`, `postmortem_chunks` in `/api/v1/system/status`, and CLI `opsweave ingest-postmortem`.
- Retrieval evaluation (`experiments/retrieval/postmortem_rag_v1/results.json`):
  - Zero regression on `retrieval_benchmark.json` (`31 -> 51` chunks: `R@1=1.0`, `R@3=1.0`, `MRR=1.0`, `nDCG@5=1.0`, `filter_accuracy=1.0`, `unanswerable_empty_rate=0.625`).
  - `postmortem_retrieval_benchmark.json` (`rrf_hybrid`): `R@1=1.0`, `R@3=1.0`, `MRR=1.0`, `nDCG@5=1.0`, `filter_accuracy=1.0` (`unanswerable_empty_rate=0.0` under TF-IDF/RRF due to generic token overlap; `1.0` under BM25 on postmortem-only corpus).
  - Adversarial upload check: `3/3` chunks quarantined (`0` indexed), `redactions_applied=1`, `secret_persisted_on_disk=false`, `injected_chunk_retrieved=false`.

## 3. Calibrated Cross-Modality Contradiction Analysis (Falsified Abstention)

- Evaluated unit-aligned leader disagreement across `720` windows (`RE2` quiet `n=245` fitted at `q95`/`q99` with `0.0`/`0.2` relative margin).
- Legacy unaligned `0.5` fired on `7.8%` (`28/360`) of healthy placebo windows and `31.7%` (`114/360`) of real faults (`87/114` contained GT).
- Calibrated `q99` + `0.2` margin (`cusum_max > 17572.5`, `log_template_jsd > 0.4985`, `trace_self_p95_log_ratio > 0.6502`) achieved **`0.0%` (`0/270`) `RE2` placebo** and **`1.1%` (`1/90`) `RE3` placebo**, vs **`8.1%` (`29/360`) real faults** — where the true root cause was among the disagreeing leaders in **`21/29` (`72.4%`)** cases (`9/9` `RE2-OB`, `8/9` `RE2-SS`, `4/4` `RE2-TT`).
- Wired into `workflow.py` as an **advisory warning** (non-abstaining per `ADR-0012`) rather than forcing `CONFLICTING_EVIDENCE`.

## Remaining Honest Limitations

- Live local Docker Compose and OpenTelemetry Demo (`E12`) remain `NOT_MEASURED` pending free RAM (`>= 4–5 GiB`).
- `docs/postmortems/` contains benchmark-derived summaries, not production outages.
- `unanswerable_empty_rate=0.0` on TF-IDF/RRF in `postmortem_retrieval_benchmark.json` reflects missing positive minimum TF-IDF score floor on generic tokens (`"loss"`).
