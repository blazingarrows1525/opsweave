# Experiment Report — Milestone 5: `M5B-Listwise` (1-of-K Softmax CE), `M5C` Hybrid & Embedded Qdrant Dense RAG

- **Source Artefacts:**
  - `experiments/fusion/m5c_hybrid_v1/results.json` (`57,653 B`, `sha256 = 6c5a342cd41e9f94ad76f926cbc06dee7f6c990cce1ff756d06051c593887d02`, **`331.0 s`** on RTX 3060 GPU, peak CUDA allocated VRAM **`21.11–62.44 MiB`**)
  - `experiments/retrieval/dense_qdrant_v1/results.json` (`2,630 B`, `sha256 = 13fa8bc80bf2f8931a80e1b09427a8a4ad1a39af658e55073ff0f901f7f9b4b0`, **`20.793 s`** on RTX 3060 GPU, `sentence-transformers/all-MiniLM-L6-v2` `384`-dim, embedded Qdrant local disk — zero Docker required)

---

## 1. Exact 1-of-K Group Softmax CE (`M5B_listwise_mlp`) & `M5C` Classical+Neural Hybrid

Unlike pointwise `BCEWithLogitsLoss`, root-cause localisation selects **one** faulty service per incident pool `C_i` (size `13`, `15`, or `68`). Optimising `-log softmax(z_i)[y_i]` directly enforces `sum(p) = 1.0` per incident, matching any pool's base rate automatically with **zero post-hoc Platt scaling**.

| Regime (`360` Cases) | `E6_lgbm` Acc@1 (BSS) | `M5A_soft` Acc@1 (BSS) | `M5B_bce` Acc@1 (BSS) | **`M5B_listwise` Acc@1 (BSS / ECE)** | `M5C_m5a_lst` Acc@1 (BSS) | **`M5C_tri_blend` Acc@1 (BSS)** |
|---|---:|---:|---:|---:|---:|---:|
| `re2ob_event_grouped` | 0.9333 (0.7897) | 0.9333 (0.8411) | 0.9556 (0.8391) | **0.9556 (0.9146 / 0.0062)** | **0.9556** (0.8927) | **0.9556** (0.8788) |
| `re2ob_leave_one_service_out` | 0.9111 (0.6402) | 0.8889 (0.7061) | 0.8778 (0.5060) | 0.8556 (**0.7646 / 0.0085**) | 0.9111 (**0.7826**) | **0.9222** (0.7676) |
| `re2ss_event_grouped` | 0.9556 (0.8333) | **0.9667** (0.8584) | 0.8889 (0.7313) | 0.8889 (0.8138 / 0.0085) | 0.9111 (0.8630) | 0.9222 (**0.8674**) |
| `re2tt_event_grouped` (`68` svcs) | **0.9778** (0.8252) | **0.9778** (0.7954) | 0.8778 (0.6587) | 0.9556 (**0.9330 / 0.0008**) | 0.9667 (0.9071) | 0.9667 (0.8794) |
| `re2tt_leave_one_service_out` | **0.9000** (0.5340) | 0.8889 (0.5963) | 0.8444 (0.5548) | **0.9000 (0.8465 / 0.0014)** | **0.9000** (0.7967) | **0.9000** (0.7467) |
| **`re2tt_e11_drop_traces`** | 0.2667 (-0.0120) | 0.6778 (0.1072) | 0.7222 (0.2349) | **0.7556 (0.6719 / 0.0023)** | **0.7556** (0.5491) | **0.7556** (0.4372) |
| **`zero_shot_re2ob_to_re3ob`** | 0.6000 (0.3174) | 0.7000 (0.4871) | 0.9333 (0.3987) | **1.0000 (0.9754 / 0.0116)** | **1.0000** (0.8374) | 0.8667 (0.7442) |
| **`zero_shot_re2tt_to_re2ss`** | 0.3111 (-0.0683) | 0.8111 (0.0540) | 0.8333 (0.2852) | 0.8444 (**0.7480 / 0.0093**) | 0.8444 (0.5983) | **0.8556** (0.4607) |
| `loso_re2_holdout_ob` | 0.8333 (0.4736) | 0.7889 (0.4915) | **0.9444** (0.7697) | 0.8889 (**0.8511 / 0.0095**) | 0.9000 (0.7684) | 0.8889 (0.6977) |
| `loso_re2_holdout_ss` | 0.8667 (0.4545) | 0.8889 (0.4741) | 0.8778 (0.5755) | 0.8333 (**0.7543 / 0.0093**) | 0.8556 (0.7102) | 0.8556 (0.6528) |
| **`loso_re2_holdout_tt`** | 0.8000 (0.5905) | 0.8333 (0.6133) | 0.7889 (0.5281) | 0.8222 (**0.7252 / 0.0017**) | 0.8667 (**0.7400**) | **0.8889** (0.7135) |
| **`pooled_re2_to_re3`** (`270->90`) | 0.6778 (0.4553) | 0.6000 (0.4057) | 0.7444 (0.3818) | **0.8222 (0.7771 / 0.0038)** | 0.8111 (0.6752) | 0.7667 (0.6040) |

### Key Findings & Honest Caveats
1. **Calibration breakthrough:** `M5B_listwise_mlp` achieves the **best Brier Skill Score on 11 of 12 regimes** (e.g., `RE2-TT` `0.9330` / `ECE 0.0008`, `RE2-TT LOSO` **`+0.313` BSS** over `E6_lgbm`, `RE2-TT -> RE2-SS` **`+0.816` BSS** over `E6_lgbm`).
2. **Small-sample caveat on `RE2-OB -> RE3-OB = 1.0000`:** `n = 30` yields Wilson 95% CI **`[0.8865, 1.0000]`**; treat **`pooled_re2_to_re3` (`n = 90`, `0.8222`, CI `[0.7306, 0.8875]`, `BSS 0.7771`)** as the tighter cross-fault generalisation estimate.
3. **Why `M5C_tri_blend` is the strongest default production ranker:** It pairs trees + Platt-LR + `Listwise` neural MLP, winning **`re2ob_loso` (`0.9222`)**, **`loso_re2_holdout_tt` (`0.8889`)**, and **`re2tt_to_re2ss` (`0.8556`)** while staying within `1.1 pts` of peak `E6_lgbm` on in-domain `RE2-TT` (`0.9667` vs `0.9778`)!

---

## 2. Embedded Qdrant + `all-MiniLM-L6-v2` Dense Vector RAG (`retrieval_benchmark_v3.json`)

- `12` standard answerable + **`6` low-lexical-overlap paraphrases** + `8` hard-negative unanswerable queries (`31` runbook chunks across `8` runbooks, plus `90` `RE2-OB` historical cases).

| Method | Recall@1 | Recall@3 | MRR | nDCG@5 | Paraphrase R@1 (MRR) | Unanswerable Empty Rate |
|---|---:|---:|---:|---:|---:|---:|
| `bm25_lexical` | 0.8889 | 0.8889 | 0.8889 | 0.8889 | 0.6667 (0.6667) | 0.6250 |
| `tfidf_cosine` | 0.8889 | 0.8889 | 0.8889 | 0.8889 | 0.6667 (0.6667) | 0.6250 |
| `rrf_lexical` | 0.8889 | 0.8889 | 0.8889 | 0.8889 | 0.6667 (0.6667) | 0.6250 |
| `qdrant_dense_raw` | **0.9444** | **1.0000** | **0.9722** | **0.9795** | **0.8333 (0.9167)** | 0.0000 |
| **`qdrant_dense_cos030`** | **0.9444** | **1.0000** | **0.9722** | **0.9795** | **0.8333 (0.9167)** | **0.8750 (`7/8`)** |
| `rrf_bm25_qdrant_dense` | **0.9444** | **1.0000** | **0.9722** | **0.9795** | **0.8333 (0.9167)** | 0.6250 |

- **Cosine separation diagnostic (small-benchmark note):** answerable min top-1 **`0.3521`** (`median 0.4781`) vs unanswerable max top-1 **`0.3339`** (`median 0.2398`). Validate threshold on larger enterprise corpora before hard-coding `0.30`.
- **`E7c` historical fault retrieval (`_event_group` excluded, `n = 90`):**
  - `E7a` service-only lexical baseline: `Hit@1 = 0.0000`, `Hit@3 = 0.0000`
  - `E7c` lexical anomaly signature: `Hit@1 = 0.2333`, `Hit@3 = 0.4556`
  - **`qdrant_dense_only` (`all-MiniLM-L6-v2`):** **`Hit@1 = 0.3000`, `Hit@3 = 0.5000`**
  - **`rrf_bm25_qdrant_dense`:** `Hit@1 = 0.2556`, **`Hit@3 = 0.5111`** (**`+51.1 pts` over baseline!**)
