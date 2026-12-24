# Milestone 16 — `CrossModalGAT` Quad-Blend Challenger, Strict `LOFO` Generalization & Calibrated RAG Floor

**Date:** 2026-12-24
**Branch:** `feat/m16-quad-blend-lofo-rag-floor`
**Evidence:**
- `experiments/fusion/m5d_quad_blend_lofo_v1/results.json`
- `experiments/retrieval/rag_threshold_calibration_v1/results.json`
- `experiments/retrieval/postmortem_rag_v1/results.json`
- `scripts/evaluate_quad_blend_lofo.py`
- `scripts/evaluate_rag_thresholds.py`
- `src/opsweave/retrieval/hybrid.py`

## 1. GPU `CrossModalGAT` Quad-Blend Challenger (`M5D` vs Live `M5C v2`)

Evaluated on the sparse-JSD-masked `v2` schema (`min_jsd_window_count=10`, `69` shared E6 features) across all `360` faulty RE2/RE3 windows with observed non-causal call edges (`RE2=5,341`, `RE3=1,813`). Runtime: `274.1 s` on local RTX 3060 (`device=cuda`, peak VRAM `135.6–163.84 MiB`).

### Overall Served (`360` cases: `270` RE2 5-fold event-grouped OOF + `90` zero-shot RE3)

| Model | Acc@1 | Acc@3 | MRR | Brier Skill | ECE-10 |
|---|---:|---:|---:|---:|---:|
| `p_lgbm` | `0.8528` | `0.9750` | `0.9129` | `0.6606` | `0.009331` |
| `p_platt_lr` | `0.7861` | `0.8944` | `0.8514` | `0.6051` | `0.003943` |
| `p_listwise` | `0.8944` | `0.9750` | `0.9352` | `0.8557` | `0.001015` |
| `p_gat` | `0.8917` | `0.9722` | `0.9312` | `0.8215` | `0.002770` |
| `p_tri_v2 (served)` | `0.8972` | `0.9806` | `0.9384` | `0.7969` | `0.006806` |
| `p_quad_v3 (challenger)` | `0.8917` | `0.9806` | `0.9356` | `0.8151` | `0.006906` |
| `p_lgbm_gat` | `0.8806` | `0.9833` | `0.9301` | `0.7917` | `0.004823` |

**Promotion decision (`promoted_over_m5_prod_v2 = false`):** `p_quad_v3` did **not** beat `p_tri_v2` on overall Acc@1 (`0.8917` vs `0.8972`) or MRR (`0.9356` vs `0.9384`), so **`artifacts/m5_prod_v2/` (`M5C_tri_blend_oof_v2_jsd_min10`) remains the live served bundle.** `p_quad_v3` did improve Brier Skill (`0.7969 → 0.8151`, `+0.0182`), and both neural models alone (`p_listwise` BSS `0.8557`, ECE `0.001015`; `p_gat` BSS `0.8215`, ECE `0.002770`) were far better calibrated than tabular `p_lgbm` (BSS `0.6606`, ECE `0.009331`).

### In-Domain `RE2` (`270`) vs Zero-Shot `RE2 → RE3` (`90` code-level faults)

| Model | `RE2` OOF Acc@1 | `RE3` ZS Acc@1 | `RE3` ZS Acc@3 | `RE3` ZS MRR | `RE3` ZS BSS |
|---|---:|---:|---:|---:|---:|
| `p_lgbm` | `0.9111` | `0.6778` | `0.9667` | `0.8165` | `0.4485` |
| `p_platt_lr` | `0.9333` | `0.3444` | `0.6556` | `0.5340` | `0.1083` |
| `p_listwise` | `0.9185` | `0.8222` | `0.9667` | `0.8930` | `0.7733` |
| `p_gat` | `0.9185` | `0.8111` | `0.9667` | `0.8843` | `0.6911` |
| `p_tri_v2` | `0.9333` | `0.7889` | `0.9556` | `0.8754` | `0.6013` |
| `p_quad_v3` | `0.9222` | `0.8000` | `0.9556` | `0.8809` | `0.6422` |
| `p_lgbm_gat` | `0.9111` | `0.7889` | `0.9889` | `0.8824` | `0.6345` |

**Key tradeoff:** `p_platt_lr` ties for best on in-domain `RE2` (`0.9333`) but collapses on zero-shot `RE3` (`0.3444`), dragging `p_tri_v2` down under cross-system code-fault shift (`0.7889` vs `p_listwise` `0.8222`, `p_gat` `0.8111`, and `p_quad_v3` `0.8000`). Conversely, adding `p_gat` in `p_quad_v3` dipped in-domain `RE2-SS` (`0.8889 → 0.8667`) and `RE2-TT` (`0.9667 → 0.9556`). *(Caveat: `RE3-TT` `1.0000` spans only 2 target services.)* `p_lgbm_gat` achieved the highest pooled Acc@3 (`0.9833`) and `RE3` Acc@3 (`0.9889`, `89/90`).

### Per-Suite `p_tri_v2` vs `p_quad_v3` (`Acc@1` / `MRR`)

| Suite | Source | `p_tri_v2` Acc@1 / MRR | `p_quad_v3` Acc@1 / MRR | `p_listwise` Acc@1 | `p_gat` Acc@1 |
|---|---|---:|---:|---:|---:|
| `RE2-OB` | `oof_re2_event_grouped_5fold` | `0.9444` / `0.9685` | `0.9444` / `0.9685` | `0.9556` | `0.9556` |
| `RE2-SS` | `oof_re2_event_grouped_5fold` | `0.8889` / `0.9380` | `0.8667` / `0.9269` | `0.8444` | `0.8556` |
| `RE2-TT` | `oof_re2_event_grouped_5fold` | `0.9667` / `0.9716` | `0.9556` / `0.9661` | `0.9556` | `0.9444` |
| `RE3-OB` | `zero_shot_re2_to_re3` | `0.7333` / `0.8372` | `0.7667` / `0.8483` | `0.8000` | `0.7667` |
| `RE3-SS` | `zero_shot_re2_to_re3` | `0.6667` / `0.8056` | `0.6333` / `0.7944` | `0.6667` | `0.6667` |
| `RE3-TT` | `zero_shot_re2_to_re3` | `0.9667` / `0.9833` | `1.0000` / `1.0000` | `1.0000` | `1.0000` |

## 2. Strict Leave-One-Fault-Out (`LOFO`, `270` `RE2` cases)

Each fold held out an entire infrastructure fault class across all three `RE2` systems simultaneously (`cpu`, `delay`, `disk`, `loss`, `mem`, `socket`):

| Model | Pooled `LOFO` Acc@1 | `LOFO` Acc@3 | `LOFO` MRR | `cpu` | `delay` | `disk` | `loss` | `mem` | `socket` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `p_lgbm` | `0.9185` | `0.9741` | `0.9491` | `1.0000` | `0.8444` | `0.9556` | `0.8000` | `0.9556` | `0.9556` |
| `p_platt_lr` | `0.9407` | `0.9741` | `0.9605` | `1.0000` | `0.8667` | `0.9556` | `0.8667` | `1.0000` | `0.9556` |
| `p_listwise` | `0.9222` | `0.9741` | `0.9484` | `1.0000` | `0.8889` | `0.9556` | `0.8000` | `0.9556` | `0.9333` |
| `p_gat` | `0.9037` | `0.9630` | `0.9344` | `0.9778` | `0.8222` | `0.9556` | `0.7333` | `0.9778` | `0.9556` |
| `p_tri_v2` | `0.9444` | `0.9852` | `0.9634` | `1.0000` | `0.9111` | `0.9556` | `0.8667` | `0.9778` | `0.9556` |
| `p_quad_v3` | `0.9259` | `0.9852` | `0.9541` | `1.0000` | `0.8667` | `0.9556` | `0.8000` | `0.9778` | `0.9556` |

**Findings:**
- **`p_tri_v2` generalizes best to unseen infrastructure fault classes (`0.9444`, MRR `0.9634`)** — beating every individual model.
- Unseen `cpu` (`1.0000`), `mem` (`0.9778–1.0000`), `disk` (`0.9556`), and `socket` (`0.9333–0.9556`) transfer cleanly. Network `loss` (`0.7333–0.8667`) and `delay` (`0.8222–0.9111`) remain the hardest unseen fault classes.
- `p_gat` dipped most on unseen `loss` (`0.7333`), plausibly because its multi-task fault-class auxiliary head trains only on the 5 seen classes.

### `ADR-0011` Fault-Coverage Check (Exploratory — Placebo `p_gat` Not Yet Run)

Using the `RE2`-quiet `E6_lgbm` threshold (`0.735435`, `alpha=0.05`):
- `p_tri_v2`: `231/360` supported (`0.6417`), `Acc@1|answered = 0.9957`.
- `p_quad_v3`: `249/360` supported (`0.6917`), `Acc@1|answered = 0.9839`.
- **Caveat:** Placebo healthy-window false alarms were **not** re-evaluated for `p_gat` or `p_quad_v3` (`NOT_MEASURED`), so the threshold above is exploratory and not a calibrated production gate for `p_quad_v3`.

## 3. Calibrated RAG Unanswerable-Suppression Floor (`HybridKnowledgeIndex`)

Swept BM25 (`0.0–5.0`) and TF-IDF (`0.0–0.18`) score floors across the `51`-chunk corpus (`31` runbooks + `20` postmortems). Raw score separation on `runbooks_v2`: answerable `tfidf_p10=0.127`, unanswerable `tfidf_max=0.1026`, `bm25_max=3.3685`.

Added defaults in `src/opsweave/retrieval/hybrid.py` (**applied only when `required_tag is None`**, so explicit short tag-filtered queries like `"dropped packets on recommendationservice"` with `required_tag="loss"` are never dropped, and callers can still pass `0.0` explicitly for uncalibrated reproduction):
- `CALIBRATED_RRF_MIN_BM25 = 3.5` (unfiltered `rrf_hybrid`)
- `CALIBRATED_RRF_MIN_TFIDF = 0.105` (unfiltered `rrf_hybrid` and `tfidf_cosine`)

| Corpus & Benchmark (`rrf_hybrid`) | Uncalibrated (`0.0/0.0`) R@1 / Unans | Calibrated Default R@1 / Unans |
|---|---:|---:|
| `runbooks_only_31` on `retrieval_benchmark.json` (`v2`) | `1.0000` / `0.6250 (5/8)` | `1.0000` / `0.8750 (7/8)` |
| `combined_51` on `retrieval_benchmark.json` (`v2`) | `1.0000` / `0.6250 (5/8)` | `1.0000` / `1.0000 (8/8)` |
| `runbooks_only_31` on `retrieval_benchmark_v3.json` (`v3`) | `0.8889` / `0.6250 (5/8)` | `0.8889` / `0.8750 (7/8)` |
| `combined_51` on `retrieval_benchmark_v3.json` (`v3`) | `0.8889` / `0.6250 (5/8)` | `0.8889` / `1.0000 (8/8)` |
| `postmortem_only_20` on `postmortem_retrieval_benchmark.json` | — | `1.0000` / `1.0000 (1/1)` |
| `combined_51` on `postmortem_retrieval_benchmark.json` | `1.0000` / `0.0000 (0/1)` | `1.0000` / `0.0000 (0/1)` |

- **Adversarial postmortem check:** `3/3` chunks quarantined, `0` indexed, `secret_persisted_on_disk=false`, `injected_chunk_retrieved=false`.
- **Honest limitation:** On `combined_51`, the single unanswerable postmortem query (`"kubernetes etcd split brain certificate expiration quorum loss"`) overlaps the generic token `"loss"` in `RB-NET-LOSS-001` (`bm25=5.0451`, `tfidf=0.2173`). Suppressing it lexically would sacrifice valid answerable recall; semantic separation requires dense/reranker retrieval.

## 4. Verification Commands

- `uv run --no-sync python scripts/evaluate_quad_blend_lofo.py`
- `uv run --no-sync python scripts/evaluate_rag_thresholds.py`
- `uv run --no-sync python scripts/evaluate_postmortem_rag.py`
- `uv run --no-sync pytest tests/unit/test_retrieval_hybrid.py -v`
- Full `ruff format --check`, `ruff check`, `mypy src/opsweave`, and `pytest -v` executed before commit.

## Remaining Open Items

- Healthy-window placebo calibration (`360` windows with observed edges) for `CrossModalGAT` / `p_quad_v3` and shift-aware gating (down-weighting `p_platt_lr` under covariate shift) remain `NOT_MEASURED`.
- Live Docker Compose + OpenTelemetry Demo (`E12`) remains `NOT_MEASURED` locally (RAM constrained).
- Optional cross-encoder / dense reranker benchmark on `combined_51` `postmortems_v1` remains open.
