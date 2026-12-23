# Experiment Report — Milestone 1: RE1-OB Metrics-Only Baselines (M0 / M1 / M4)

- **Experiment ID:** `exp_re1ob_m0_m1_metrics_baseline_v1`
- **Dataset:** `RE1-OB` (`phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17`, MIT)
- **Processed Lineage:** 125 incidents, 0 quarantined, 11 warnings, 20 entity prefixes, 13,385,542 canonical rows (`metrics_v1.0.0`)
- **Split Hash (SHA-256):** `EF51351FE0E06B822D2B011FABFC0ACB2EAE6B58157FF8A37C234E74C50CF23C`
- **Candidate Features SHA-256:** `577C0FED2CF1DACE8103C711D261C266404F275E69B0ACDB761406D45A0464AD`
- **Environment Lock SHA-256:** `4DCB1A29BD3AC2BBB0AC0CB563046F6D2FF714253B20A667C79AFFE634A8D79E`
- **Seed:** `42` | **Device:** CPU only (`gpu_used=false`) | **Runtime:** `332.568 s`
- **Source Artefact:** `experiments/metrics/re1ob_m0_m1_v1/results.json`
- **Code Commit Note:** Recorded as `UNCOMMITTED` during initial run (will be tagged in Milestone 1 commit).

## 1. Data Quality Findings (Real-Data Audit)

- 114 / 125 cases passed with zero issues; 11 cases carried `warning` status due to missing values (104,555 missing cells total = 0.78% of 13,385,542 points). Zero duplicate timestamps, zero non-finite values, zero invalid timestamps, zero unparseable columns.
- **Notable upstream benchmark anomaly:** `re1ob_productcatalogservice_cpu_3` alone accounts for **99,312 of 104,555 missing values (40.76% missing)** and contains foreign entity prefixes (`carts`, `catalogue`, `front-end`, `orders`, `InboundPassthroughClusterIpv4`) typical of Sock Shop pods co-scheduled during original capture. `re1ob_cartservice_disk_3` contains `frontend-check`. Neither case was dropped or silently imputed; both remain explicitly flagged.

## 2. Primary Evaluation: All Observed Entities (Mean Pool = 13.45, Zero Label-Pool Leakage)

### Unsupervised Baselines (Fit Strictly on `window_phase == "normal"`)

| Model | Acc@1 (95% Wilson CI) | Acc@3 (95% Wilson CI) | MRR (95% Bootstrap CI) | NDCG@3 | NDCG@5 |
|---|---:|---:|---:|---:|---:|
| `M0a_random_uniform` | 0.0640 [0.0328, 0.1212] | 0.2000 [0.1393, 0.2786] | 0.2290 [0.1893, 0.2732] | 0.1414 | 0.2161 |
| `M0b_max_abs_raw_value` | 0.3040 [0.2302, 0.3895] | 0.4000 [0.3183, 0.4876] | 0.4291 [0.3578, 0.4953] | 0.3541 | 0.4233 |
| `M1d_isolation_forest` | 0.4400 [0.3561, 0.5275] | 0.7520 [0.6695, 0.8194] | 0.6280 [0.5678, 0.6886] | 0.6222 | 0.6972 |
| `M1a_robust_zscore_mad` | 0.4960 [0.4098, 0.5825] | 0.8640 [0.7930, 0.9133] | 0.6894 [0.6332, 0.7452] | 0.7177 | 0.7377 |
| `M1b_ewma` | 0.5360 [0.4488, 0.6210] | 0.8720 [0.8022, 0.9197] | 0.7176 [0.6646, 0.7675] | 0.7386 | 0.7685 |
| **`M1c_cusum`** | **0.7120 [0.6272, 0.7841]** | **0.8960 [0.8302, 0.9382]** | **0.8180 [0.7644, 0.8664]** | **0.8208** | **0.8604** |

### Per-Fault Acc@1 (MRR) — All Observed Entities (n = 25 per fault)

| Model | cpu | delay | disk | loss | mem |
|---|---:|---:|---:|---:|---:|
| `M0a_random_uniform` | 0.00 (0.19) | 0.12 (0.27) | 0.12 (0.28) | 0.08 (0.24) | 0.00 (0.17) |
| `M0b_max_abs_raw_value` | 0.20 (0.35) | 0.00 (0.16) | 0.32 (0.46) | 0.00 (0.18) | 1.00 (1.00)* |
| `M1a_robust_zscore_mad` | 0.56 (0.70) | 0.48 (0.71) | 0.60 (0.79) | 0.28 (0.47) | 0.56 (0.78) |
| `M1b_ewma` | 0.56 (0.73) | 0.68 (0.82) | 0.64 (0.79) | 0.20 (0.45) | 0.60 (0.80) |
| `M1c_cusum` | **1.00 (1.00)** | 0.40 (0.63) | **0.96 (0.97)** | **0.32 (0.55)** | **0.88 (0.93)** |
| `M1d_isolation_forest` | 0.72 (0.83) | 0.24 (0.50) | 0.48 (0.65) | 0.24 (0.48) | 0.52 (0.67) |

*`M0b_max_abs_raw_value` scores 1.00 on `mem` purely because raw memory unit scale dwarfs cpu/latency/load, confirming naive raw-value scaling fails on `delay`/`loss` (0.00).*

### Point-Level Diagnostic (Robust Z-Score > 3.5, Conditioned on Ground-Truth Service)

- Precision: **0.9281** | Recall: **0.6211** | F1: **0.7442**
- In-sample normal FP rate: **0.047637** (note: optimistic because median/MAD are estimated on the same normal window)
- Detection delay after `inject_time`: median **6.0 s**, p90 **13.0 s** (`125 / 125` detected, `0` missed)

## 3. Supervised Metrics-Only Rankers (Grouped CV, All Observed Entities)

| CV Scheme (Groups) | Model | Acc@1 (95% CI) | Acc@3 | MRR | NDCG@5 | Brier | ECE (10-bin) |
|---|---|---:|---:|---:|---:|---:|---:|
| `event_grouped` (25) | `M0c_frequency_prior` | 0.0000 [0.0000, 0.0298] | 0.3200 | 0.2767 | 0.4510 | - | - |
| `event_grouped` (25) | `M4a_metrics_logreg` | **0.8400** [0.7658, 0.8940] | **0.9520** | **0.8975** | **0.9230** | 0.038691 | 0.049019 |
| `event_grouped` (25) | `M4b_metrics_lightgbm` | **0.8400** [0.7658, 0.8940] | 0.9120 | 0.8906 | 0.9006 | 0.024594 | 0.020428 |
| `leave_one_fault_out` (5) | `M0c_frequency_prior` | 0.2000 [0.1393, 0.2786] | 0.6000 | 0.4567 | 0.5897 | - | - |
| `leave_one_fault_out` (5) | `M4a_metrics_logreg` | **0.8800** [0.8114, 0.9259] | **0.9120** | **0.9119** | **0.9160** | 0.042257 | 0.043602 |
| `leave_one_fault_out` (5) | `M4b_metrics_lightgbm` | 0.7360 [0.6525, 0.8054] | 0.9040 | 0.8324 | 0.8554 | 0.029091 | 0.021502 |
| `leave_one_service_out` (5) | `M0c_frequency_prior` | 0.0000 [0.0000, 0.0298] | 0.0000 | 0.1790 | 0.3095 | - | - |
| `leave_one_service_out` (5) | `M4a_metrics_logreg` | **0.8320** [0.7568, 0.8874] | **0.9280** | **0.8905** | **0.9176** | 0.036765 | 0.047149 |
| `leave_one_service_out` (5) | `M4b_metrics_lightgbm` | 0.8080 [0.7302, 0.8674] | 0.9040 | 0.8713 | 0.8912 | 0.025459 | 0.021751 |

## 4. Secondary Diagnostic: Infra-Filtered Pool (Mean Pool = 11.05)

Excluding label-free proxy/sidecar prefixes (`passthroughcluster`, `frontend-external`, `main`):
- `M1a_robust_zscore_mad`: Acc@1 **0.5840** (+8.8 pts vs all-entity), Acc@3 0.8800, MRR 0.7455
- `M1b_ewma`: Acc@1 **0.6160** (+8.0 pts), Acc@3 0.8880, MRR 0.7674
- `M1c_cusum`: Acc@1 **0.7120** (unchanged), Acc@3 0.9120, MRR 0.8213
- `M4a_metrics_logreg` (`event_grouped`): Acc@1 **0.8480**, Acc@3 **0.9520**, MRR **0.9015**

## 5. Interpretation & Limitations

1. **Simple linear fusion beats trees on unseen fault types:** `M4a_metrics_logreg` beat `M4b_metrics_lightgbm` by **+14.4 pts Acc@1** under `leave_one_fault_out` (0.880 vs 0.736). With only 125 incidents, tree splits overfit fault-specific thresholds.
2. **Packet loss (`loss`) and delay (`delay`) expose metric-only limits:** Unsupervised `M1c_cusum` reaches 1.00 (`cpu`), 0.96 (`disk`), 0.88 (`mem`), but drops to **0.40 (`delay`)** and **0.32 (`loss`)**. This directly motivates expanding to **logs + traces (`RE2-OB`)** in the next phase.
3. **Calibration warning:** Supervised models use `class_weight="balanced"`; raw outputs are ranking scores, not calibrated incident probabilities.
4. **Known engineering items:**
   - `scikit-learn 1.10` warns that `LogisticRegression(C=...)` is deprecated in favour of `alpha=1/C`.
   - `evaluate_model.py` took `332.57 s` primarily from ~1,681 single-threaded `IsolationForest` fits and pure-Python EWMA/CUSUM loops.
   - Cross-system generalisation (`RE1-SS`, `RE1-TT`) is `NOT_MEASURED`.
   - GPU benchmarks (`torch`, Ollama VRAM/throughput) are `NOT_MEASURED` (CPU-only Milestone 1).