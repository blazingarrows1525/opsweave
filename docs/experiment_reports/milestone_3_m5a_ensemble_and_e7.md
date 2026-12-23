# Experiment Report — M5A Modality-Gated Ensemble, E7 Anomaly-Signature Retrieval & Runbook v2

- **Source Artefacts:**
  - `experiments/fusion/m5a_ensemble_v1/results.json` (SHA-256: `0a8c560eefb0f9934eb30fec030ec9cdf9b5bf3d203c8ed2bf6c7314d2048259`)
  - `experiments/retrieval/phase7_8_eval_v1/results.json` (`exp_phase7_phase8_rag_langgraph_verifier_v2`)

## 1. M5A Calibrated Ensemble & Unsupervised Modality-Gated Router

All gate weights are computed strictly from each incident's own observed telemetry distribution (presence × spatial entropy concentration × signal strength) with **zero target labels** and **zero test-domain fitting**.

| Evaluation Regime | Gate Weights `(m, l, t)` | `E6_lgbm` Acc@1 (BSS) | `E6_platt_lr` Acc@1 (BSS) | `M5A_soft_blend_e6` Acc@1 (BSS / ECE) | `M5A_modality_gated_e6p35` Acc@1 (MRR / BSS) | `M5A_topo_safe_gated` Acc@1 (BSS / ECE) |
|---|---|---:|---:|---:|---:|---:|
| `RE2-OB` `event_grouped` | `(0.435, 0.091, 0.474)` | 0.9333 (0.7897) | 0.9222 (0.8273) | **0.9333 (0.8411 / 0.0091)** | **0.9333 (0.9639 / 0.7494)** | 0.9222 (0.8267 / 0.0217) |
| `RE2-OB` `leave_one_fault_out` | `(0.419, 0.101, 0.480)` | 0.9333 (0.8528) | 0.9222 (0.8462) | **0.9444 (0.8749 / 0.0106)** | **0.9444 (0.9685 / 0.7641)** | **0.9444 (0.8511 / 0.0229)** |
| `RE2-OB` `leave_one_service_out` | `(0.435, 0.091, 0.474)` | **0.9111** (0.6402) | 0.8667 (0.6341) | 0.8889 (**0.7061 / 0.0157**) | 0.7333 (0.8371 / 0.4977) | 0.8667 (**0.6895 / 0.0239**) |
| **`RE2-OB -> RE3-OB` Zero-Shot** | **`(0.318, 0.476, 0.206)`** | 0.6000 (0.3174) | 0.7667 (**0.4925**) | 0.7000 (0.4871 / 0.0326) | **0.8667 (0.9333 / 0.4688)** | 0.7667 (0.4879 / 0.0905) |

### Key Scientific Takeaways
1. **Automatic regime shift detection without labels:** On `RE2-OB` infra faults, the gate assigns `0.091` weight to logs; on unseen `RE3-OB` code faults, it shifts automatically to **`0.476`** logs.
2. **Calibration rescue on `RE3-OB`:** `E2_lgbm` alone hits `0.8667` Acc@1 but collapses to **`BSS = -0.8199, ECE = 0.2738`**. `M5A_modality_gated_e6p35` preserves **`0.8667` Acc@1 / `0.9333` MRR** while lifting calibration to **`BSS = +0.4688`**.
3. **Why hub-service bias matters (`M5A_topo_safe_gated`):** Using raw `E3_lgbm` traces (`0.1333` LOSO!) inside the gate hurt `leave_one_service_out` (`0.7333`). Replacing raw `E3` with topology-normalised `E6_platt_lr` recovered **`+13.3 pts` (`0.7333 -> 0.8667`, `BSS 0.6895`)**.
4. **Honest overfitting caution on `within_re3ob_event_grouped`:** Tree models scored `1.0000` (`n=30`, small non-uniform service×fault grid); treat `zero_shot_re2ob_to_re3ob` as the primary generalisation estimate, NOT within-`RE3-OB`.

## 2. E7 Historical Retrieval Lift (Unsupervised Anomaly Signatures, Leave-One-Event-Group-Out, `n=90`)

| Strategy | Same-Fault Hit@1 | Same-Fault Hit@3 | Same-Service Hit@3 |
|---|---:|---:|---:|
| `E7a` Service-only baseline (v1) | 0.0000 | 0.0000 | **0.9889** |
| `E7b` Anomaly signature + top metric service | **0.1444** | **0.3222** | 0.7333 |
| **`E7c` Anomaly signature only (service-agnostic)** | **0.2333** | **0.4556** | — |

## 3. Runbook Retrieval Benchmark v2 (`12` Answerable + `8` Hard-Negative Unanswerable)

- English stopword filtering added to `_tokenise()` and `TfidfVectorizer` (keeping technical tokens like `no`, `not`, `zero`, `oom`, `cpu`, `io`, `delay`, `loss`).
- `bm25_lexical`, `tfidf_cosine`, and `rrf_hybrid`: Recall@1 = **`1.0000`**, MRR = **`1.0000`**, nDCG@5 = **`1.0000`**, Filter Accuracy = **`1.0000`**, Unanswerable Empty Rate = **`0.6250` (`5/8`)** (up from `0.5000` on v1).
- Remaining `3/8` false positives (`kubernetes`, `redis`, `terraform`) share legitimate vocabulary with Online Boutique / OpsWeave runbooks — honest boundary of pure lexical retrieval vs dense neural bi-encoders (`NOT_MEASURED`).
