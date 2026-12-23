# Experiment Report — Milestone 2: Multi-System Metrics (RE1-OB / RE1-SS / RE1-TT) & E10 Zero-Shot Transfer

- **Datasets (`phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17`, MIT):**
  - `RE1-OB` (Online Boutique): `125` cases (`114` valid, `11` warning, `0` quarantined), `1,681` candidate rows (mean pool `13.45`), `runtime=361.179 s`, `candidate_features_sha256 = 5216183E26D6E720A6F0346583B8154C326D64843800F872F33CEFD6402F23BF`
  - `RE1-SS` (Sock Shop): `125` cases (`100` valid, `25` warning, `0` quarantined), `1,876` candidate rows (mean pool `15.01`), `runtime=261.055 s`, `candidate_features_sha256 = 7CABD57CA9A0922EFB105FFC0EB54E86D976417C13FE20C5D3BE43AB759FD489`
  - `RE1-TT` (Train Ticket): `125` cases (`5` valid, `120` warning, `0` quarantined), `8,000` candidate rows (mean pool `64.00`), `runtime=1104.948 s`, `candidate_features_sha256 = B9506EF880AAB48FD43A44FB7CB025169FE7C70F33A7CB2B14603B6B38439120`
- **Source Artefacts:**
  - `experiments/metrics/re1ob_m0_m1_v1/results.json` (SHA-256: `e0511c024ffee4429d249c5f2081156f8e402c6817e44e8257cf60f8ebce890c`)
  - `experiments/metrics/re1ss_m0_m1_v1/results.json` (SHA-256: `ab5b88b4e435a211275d54d1c0f1ada23322d373b8b8228d0f02fb22e6c6afc0`)
  - `experiments/metrics/re1tt_m0_m1_v1/results.json` (SHA-256: `736dd83eb75d26d385add0c3f6bd6d518b89e6226273a421560f7014610b54d1`)
  - `experiments/metrics/e10_cross_system_re1/results.json` (SHA-256: `6bd709acfd09800641cd7e9e96d80af1229c3105af1585f1224f6af2e652c5ee`)

## 1. Unsupervised Baselines (All Observed Entities — No Ground-Truth Pool Filtering)

| Model | RE1-OB Acc@1 (MRR) | RE1-SS Acc@1 (MRR) | RE1-TT Acc@1 (MRR) |
|---|---:|---:|---:|
| `M0a_random_uniform` | 0.0640 (0.2290) | 0.0720 (0.2166) | 0.0000 (0.0565) |
| `M0b_max_abs_raw_value` | 0.3040 (0.4291) | 0.0960 (0.2854) | 0.0480 (0.1478) |
| `M1a_robust_zscore_mad` | 0.4960 (0.6894) | 0.7120 (0.8420) | 0.2000 (0.4422) |
| `M1b_ewma` | 0.5360 (0.7176) | 0.7200 (0.8400) | 0.2000 (0.4364) |
| **`M1c_cusum`** | **0.7120 (0.8180)** | **0.8560 (0.9213)** | **0.6000 (0.7528)** |
| `M1d_isolation_forest` | 0.4400 (0.6280) | 0.3600 (0.5662) | 0.0640 (0.2363) |

## 2. In-System Supervised CV (`event_grouped`, 5 Folds)

| System | Model | Acc@1 (95% CI) | Acc@3 | MRR | NDCG@5 | Brier (BSS) | ECE (10-bin) |
|---|---|---:|---:|---:|---:|---:|---:|
| `RE1-OB` | `M4a_metrics_logreg` | 0.8400 [0.7658, 0.8940] | 0.9600 | 0.8983 | 0.9208 | 0.035862 (0.4790) | 0.043774 |
| `RE1-OB` | `M4b_metrics_lightgbm` | 0.8320 [0.7568, 0.8874] | 0.9280 | 0.8927 | 0.9111 | 0.022460 (0.6737) | 0.017175 |
| **`RE1-OB`** | **`M4c_metrics_logreg_platt`** | **0.8720 [0.8022, 0.9197]** | 0.9440 | **0.9161** | **0.9339** | **0.019110 (0.7224)** | **0.011152** |
| `RE1-SS` | `M4a_metrics_logreg` | 0.9040 [0.8397, 0.9442] | 1.0000 | 0.9507 | 0.9635 | 0.018265 (0.7063) | 0.022779 |
| **`RE1-SS`** | **`M4b_metrics_lightgbm`** | **0.9280 [0.8688, 0.9617]** | 0.9840 | **0.9539** | 0.9602 | **0.012116 (0.8052)** | **0.009430** |
| `RE1-SS` | `M4c_metrics_logreg_platt` | 0.9040 [0.8397, 0.9442] | 1.0000 | 0.9507 | 0.9635 | 0.013880 (0.7768) | 0.017426 |
| `RE1-TT` | `M4a_metrics_logreg` | 0.8000 [0.7214, 0.8607] | 0.9360 | 0.8743 | 0.9036 | 0.019751 (**-0.2841**) | 0.028194 |
| `RE1-TT` | `M4b_metrics_lightgbm` | 0.8080 [0.7302, 0.8674] | 0.9520 | 0.8769 | 0.8981 | 0.009029 (0.4129) | 0.010490 |
| **`RE1-TT`** | **`M4c_metrics_logreg_platt`** | **0.8240 [0.7479, 0.8808]** | **0.9520** | **0.8938** | **0.9185** | **0.005338 (0.6530)** | **0.002500** |

## 3. E10 Zero-Shot Cross-System Transfer (`leave_one_system_out`, `34` Shared Features, `6.57 s`)

| Holdout System | Model | Acc@1 (95% CI) | Acc@3 | MRR | Brier (BSS) | ECE (10-bin) |
|---|---|---:|---:|---:|---:|---:|
| `RE1-OB` (pool 13.45) | `M4a_metrics_logreg` | 0.4560 [0.3713, 0.5433] | 0.6960 | 0.5981 | 0.058663 (0.1477) | 0.053220 |
| **`RE1-OB`** | **`M4b_metrics_lightgbm`** | **0.8000 [0.7214, 0.8607]** | **0.9520** | **0.8782** | **0.041280 (0.4003)** | **0.037743** |
| `RE1-OB` | `M4c_metrics_logreg_platt` | 0.4800 [0.3943, 0.5669] | 0.6880 | 0.6082 | 0.051600 (0.2503) | 0.049487 |
| `RE1-SS` (pool 15.01) | `M4a_metrics_logreg` | 0.8800 [0.8114, 0.9259] | 0.9920 | 0.9367 | 0.076268 (-0.2263) | 0.116102 |
| **`RE1-SS`** | **`M4b_metrics_lightgbm`** | **0.9280 [0.8688, 0.9617]** | **1.0000** | **0.9627** | 0.031272 (0.4972) | 0.052831 |
| `RE1-SS` | `M4c_metrics_logreg_platt` | 0.9200 [0.8590, 0.9560] | **1.0000** | 0.9587 | **0.012364 (0.8012)** | **0.010245** |
| `RE1-TT` (pool 64.00) | `M4a_metrics_logreg` | 0.7200 [0.6356, 0.7912] | 0.9600 | 0.8333 | 0.030946 (-1.0120) | 0.049768 |
| **`RE1-TT`** | **`M4b_metrics_lightgbm`** | **0.7600 [0.6781, 0.8264]** | 0.9440 | **0.8501** | 0.018378 (-0.1949) | 0.030338 |
| `RE1-TT` | `M4c_metrics_logreg_platt` | 0.7440 [0.6610, 0.8124] | 0.9440 | 0.8453 | **0.010663 (0.3068)** | **0.018401** |

## 4. Pairwise Zero-Shot Transfer (`Acc@1` — `RE1-*` → `RE1-*`)

| Direction | LogReg (`M4a`) | LightGBM (`M4b`) | Platt-LR (`M4c`) |
|---|---:|---:|---:|
| `RE1-OB -> RE1-SS` | 0.8240 | **0.9360** | 0.9120 |
| `RE1-OB -> RE1-TT` | 0.6480 | **0.7280** | 0.6720 |
| `RE1-SS -> RE1-OB` | 0.4080 | 0.7760 | **0.8240** |
| `RE1-SS -> RE1-TT` | 0.6320 | 0.7200 | **0.7280** |
| `RE1-TT -> RE1-OB` | 0.4640 | **0.7200** | 0.6880 |
| `RE1-TT -> RE1-SS` | 0.9200 | 0.8880 | **0.9360** |

## 5. Key Findings & Calibration Warnings

1. **CUSUM dominates unsupervised detectors across every topology:** On the hardest 64-service Train Ticket pool (`RE1-TT`), `M1c_cusum` reaches `0.6000` Acc@1 (`0.9120` Acc@3) vs `0.2000` for MAD/EWMA and `0.0000` random uniform.
2. **Platt scaling is mandatory under severe class imbalance:** Uncalibrated `class_weight="balanced"` Logistic Regression (`M4a`) exhibits negative Brier Skill Score on `RE1-TT` (**`-0.2841`** in-system, **`-1.0120`** zero-shot) because balanced weights inflate tail probabilities relative to the `1/64` base rate. Platt scaling flips BSS to **`+0.6530`** in-system (`ECE 0.0025`) and **`+0.3068`** zero-shot.
3. **Tree models handle cross-system scale shifts better than raw linear weights:** In `holdout_RE1-OB`, `M4b_metrics_lightgbm` achieves **`0.8000`** Acc@1 vs `0.4560` LogReg (`+34.4 pts`), indicating non-linear invariance across microservice metrics regimes.
4. **Honest data-quality note:** `120 / 125` `RE1-TT` cases are tagged `warning` by the strict missingness/prefix validator; `RE1-OB` contains leaked Sock Shop service prefixes in `re1ob_productcatalogservice_cpu_3`.
