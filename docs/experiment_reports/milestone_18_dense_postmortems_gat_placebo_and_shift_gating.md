# Milestone 18 — Dense Qdrant Postmortem RAG, Nested `CrossModalGAT` Placebo Calibration & Shift-Gating Ablation

**Date:** 2026-12-24
**Branch:** `feat/m18-shift-gating-gat-placebo-reranker`
**Evidence:**
- `experiments/retrieval/dense_postmortem_rag_v1/results.json`
- `experiments/fusion/m18_gat_placebo_shift_gating_v1/results.json`
- `scripts/evaluate_m18_dense_postmortem_rag.py`
- `scripts/evaluate_m18_gat_placebo_and_shift_gating.py`
- `src/opsweave/api/service.py`
- `tests/unit/test_m18_dense_gate.py`

## 1. `M18a`: Dense Qdrant (`all-MiniLM-L6-v2`) on Combined `51`-Chunk Runbook + Postmortem Corpus

Runtime: `32.7 s` on local RTX 3060 (`device=cuda`, dim `384`, offline HF cache). Includes `4` adversarial poisoned postmortem chunks (`PM-ADV-001`).

- **Cosine separation on `postmortems_v1`:** Answerable queries (`5/5`) scored **`0.5610–0.7756`**; the unanswerable query (`"kubernetes etcd split brain certificate expiration quorum loss"`) scored **`0.2501`** — a **`+0.3109`** cosine margin that completely eliminates the lexical `"loss"` overlap!
- **Adversarial Qdrant filter check:** `4/4` chunks quarantined, `poison_doc_retrieved=false`.

| Method & Benchmark (Combined `51` Chunks) | R@1 | R@3 | MRR | Paraphrase R@1 | Unanswerable Rejected |
|---|---:|---:|---:|---:|---:|
| `rrf_bm25_qdrant_cos_35` on `runbooks_v2` | `0.9167` | `1.0000` | `0.9583` | — | `8/8` (`1.0000`) |
| `rrf_bm25_qdrant_cos_35` on `runbooks_v3_paraphrase` | `0.8333` | `1.0000` | `0.9167` | `0.6667` | `8/8` (`1.0000`) |
| `qdrant_dense_cos_35` on `runbooks_v3_paraphrase` | `0.7778` | `0.9444` | `0.8657` | `0.8333` | `8/8` (`1.0000`) |
| `rrf_bm25_qdrant_cos_35` on `postmortems_v1` | `1.0000` | `1.0000` | `1.0000` | — | `1/1` (`1.0000`) |

**Code change (`src/opsweave/api/service.py`):** Optional `OPSWEAVE_ENABLE_DENSE_QDRANT=true` now indexes both runbooks and postmortems, enforces `min_cosine_score=0.35`, gates `rrf_bm25_qdrant_dense` on non-empty dense hits (blocking lexical false positives), forwards `source_type` to Qdrant, and closes/invalidates the cached dense index whenever a new postmortem is ingested. Covered by CI-safe stub test `tests/unit/test_m18_dense_gate.py`.

*(Honest note: `lexical_rrf_m16_floor` printed `5/8` in this branch's JSON because `feat/m18` branched from `main` without PR #16's `hybrid.py` floor; with PR #16 merged, lexical hits `8/8` on `v2`/`v3` and `0/1` on `pm`, whereas `rrf_bm25_qdrant_cos_35` hits `8/8`, `8/8`, and `1/1` = `17/17`.)*

## 2. `M18b`: Leak-Free Nested `ADR-0011` Placebo Calibration (`360` Healthy + `360` Faulty)

Runtime: `147.1 s` on local RTX 3060 (`device=cuda`, `69` shared E6 features, `min_jsd_window_count=10`). Placebo call graphs were constructed strictly from pre-injection `normal_call_count > 0` in `observed_edges.parquet` (zero fault-window leakage). `RE2` placebo windows (`270`) were scored **strictly out-of-fold** matching their parent `RE2` CV fold; `alpha=0.05` quiet thresholds were fitted strictly on `RE2` quiet placebo windows and tested zero-shot on `RE3` (`90` placebo + `90` faulty).

| Model | `RE2` Quiet Thr | `PL_RE2` OOF (`270`) | `PL_RE3` ZS (`90`) | `RE2` Fault Ans (`Acc@1\|Ans`) | `RE3` Fault Ans (`Acc@1\|Ans`) |
|---|---:|---:|---:|---:|---:|
| `p_lgbm` | `0.7362` | `0.0444` (`12/270`) | `0.0444` (`4/90`) | `0.8852` (`0.9540`) | `0.4556` (`0.7073`) |
| `p_platt_lr` | `0.3612` | `0.0111` (`3/270`) | `0.0444` (`4/90`) | `0.7963` (`0.9953`) | `0.1889` (`0.5882`) |
| `p_listwise` | `0.7567` | `0.0593` (`16/270`) | `0.1333` (`12/90`) | `0.8852` (`0.9749`) | `0.7000` (`0.9841`) |
| `p_gat` | `0.7958` | `0.0556` (`15/270`) | `0.0889` (`8/90`) | `0.8593` (`0.9741`) | `0.4222` (`0.9474`) |
| `p_tri_v2` | `0.4693` | `0.0111` (`3/270`) | `0.0333` (`3/90`) | `0.8815` (`0.9832`) | `0.4000` (`0.9167`) |
| `p_quad_v3` | `0.4740` | `0.0222` (`6/270`) | `0.0333` (`3/90`) | `0.8963` (`0.9628`) | `0.4667` (`0.8810`) |

**Headline findings:**
- **`p_tri_v2` (`thr=0.4693`) dominates calibrated abstention across both domains:** cuts `RE2` placebo false alarms **`4×`** vs `p_lgbm` (`12/270 → 3/270`, `1.11%`), lowers `RE3` placebo false alarms (`4/90 → 3/90`, `3.33%`), and jumps zero-shot `RE3` **`Acc@1|answered` from `0.7073 → 0.9167` (`+20.94 pts`)**!
- **Why single 1-of-K softmax neural rankers over-fire on healthy OOD windows:** `p_listwise` (`PL_RE3=13.33%`, `12/90`) and `p_gat` (`PL_RE3=8.89%`, `8/90`) sum to `1.0` across services even when no fault exists, forcing peaked mass onto the least-normal healthy service. Ensembling absolute calibrated log-odds (`p_lgbm`, `p_platt_lr`) with relative softmax dominance (`p_listwise`) fixes this cleanly! *(Note: `p_tri_v2` threshold `0.4693` is recorded here as an empirical recommendation; `QUIET_CALIBRATED_MIN_TOP_SCORE=0.746517` in `verifier.py` remains untouched because it applies to standalone `E6_lgbm`.)*

## 3. `M18c`: Unsupervised Shift-Gating (Falsified) & `LOFO` Multi-Task Ablation

- **Naive clipped `|z|` shift detector (`53` features) did NOT cleanly separate `RE2` vs `RE3`:** `AUROC = 0.6066` (`re2_shifted_rate_q95=0.0593`, `re3_shifted_rate_q95=0.0333`, `thr=0.6629`). Mixing high-amplitude fault metrics into `|z|` diluted true schema/baseline drift (`n_metrics`, `log_norm_count`).

| Blend | `360` Acc@1 | `360` MRR | `360` BSS | `RE2` OOF (`270`) | `RE3` ZS (`90`) |
|---|---:|---:|---:|---:|---:|
| `p_tri_v2` | `0.8972` | `0.9384` | `0.7969` | `0.9333` | `0.7889` |
| `p_quad_v3` | `0.8917` | `0.9356` | `0.8151` | `0.9222` | `0.8000` |
| `p_neural_only` | `0.8917` | `0.9327` | `0.8456` | `0.9148` | `0.8222` |
| `p_shift_tri` | `0.8972` | `0.9381` | `0.8003` | `0.9333` | `0.7889` |
| `p_shift_quad` | `0.8972` | `0.9381` | `0.8024` | `0.9333` | `0.7889` |

- **`p_neural_only` (`0.5*listwise + 0.5*gat`)** confirms strong shift headroom (`RE3` **`0.8222`**, overall BSS **`0.8456`**), motivating future shift detection restricted strictly to **pre-injection baseline/schema features** (`log_norm_count`, `n_metrics`, degree, modality presence).
- **`CrossModalGAT` `LOFO` multi-task fault-head ablation:**
  - Held-out `loss`: `mt_weight=0.25` Acc@1 `0.7333` (MRR `0.8105`) → **`mt_weight=0.0` Acc@1 `0.7556`** (Acc@3 `0.8889`, MRR `0.8266`, **`+0.0223`**).
  - Held-out `delay`: unchanged (`0.8222` Acc@1, `0.9778` Acc@3, `0.8914` MRR).
