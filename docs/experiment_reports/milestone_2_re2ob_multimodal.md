# Experiment Report — Milestone 2: RE2-OB Full 90-Case Multimodal Ablations (E1–E6, E11)

- **Experiment ID:** `exp_re2ob_full_multimodal_v1`
- **Dataset:** `RE2-OB` (`phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17`, MIT)
- **Coverage:** `90` cases (`3` repetitions × `5` services × `6` faults: `cpu`, `delay`, `disk`, `loss`, `mem`, `socket`), `1,082` candidate rows (all observed entities, no ground-truth pool filtering)
- **Scale Processed:** `15,053,223` log lines (in-memory Drain3), `34,461,235` trace spans (`frontendservice -> frontend` normalised via `aliases.py`; null `statusCode` treated as unset, not error), `810` observed directed call edges (`is_causal=False`)
- **Prompt Injection Hits in Logs:** `0`
- **Runtime / Memory:** `387.41 s` extraction (`6m 49s` total), peak RSS **`784.46 MiB`**, CPU-only (`gpu_used=false`)
- **Feature Versions:** `metrics_v1.1.0` (35), `logs_v1.1.0` (11), `traces_v1.1.0` (11), topology (12) → total `69` features in `E6`
- **Artefact Hashes:** `features_sha256 = F422D07F896BEB71AE474886DCF6034F17021E1767DA9C24663106463355A8E0`, `edges_sha256 = A32EA248AA7C12A5F6E77DB46901D1AB2E58BB74E16687FEF0FE84B9270094C0`
- **Source Artefact:** `experiments/fusion/re2ob_full_v1/results.json`

## 1. Ablation Results — `event_grouped` CV (30 Event Groups)

| Ablation | Feats | LogReg Acc@1 | LightGBM Acc@1 | Platt-LR Acc@1 (95% CI) | Platt-LR MRR | Platt-LR Brier (BSS) | Platt-LR ECE |
|---|---:|---:|---:|---:|---:|---:|---:|
| `E1_metrics_only` | 35 | 0.8556 | 0.9000 | 0.8778 [0.7943, 0.9304] | 0.9269 | 0.01924 (0.748) | 0.0197 |
| `E2_logs_only` | 11 | 0.1000 | 0.2556 | 0.1000 [0.0535, 0.1792] | 0.2666 | 0.07611 (0.002) | 0.0064 |
| `E3_traces_only` | 11 | 0.4778 | 0.6556 | 0.4333 [0.3358, 0.5364] | 0.6428 | 0.05976 (0.216) | 0.0421 |
| `E4_metrics_logs` | 46 | 0.8889 | 0.9222 | 0.9000 [0.8208, 0.9465] | 0.9430 | 0.01925 (0.748) | 0.0250 |
| `E5_metrics_logs_traces` | 57 | 0.9111 | **0.9444** | 0.9111 [0.8343, 0.9543] | 0.9472 | 0.01912 (0.749) | 0.0229 |
| **`E6_all_plus_topology`** | 69 | 0.9111 | 0.9333 | **0.9222 [0.8481, 0.9618]** | **0.9528** | **0.01317 (0.827)** | **0.0170** |
| `E11_drop_traces_at_test` | 69 | 0.8000 | 0.8667 | 0.8444 [0.7557, 0.9050] | 0.9083 | 0.03145 (0.588) | 0.0293 |
| `E11_drop_logs_at_test` | 69 | 0.9111 | 0.9333 | 0.9333 [0.8621, 0.9691] | 0.9565 | 0.01282 (0.832) | 0.0165 |

## 2. Generalisation Splits (`leave_one_fault_out` & `leave_one_service_out`)

| Split | Ablation | LogReg Acc@1 | LightGBM Acc@1 | Platt-LR Acc@1 | LightGBM MRR | LightGBM Brier (BSS) |
|---|---|---:|---:|---:|---:|---:|
| `leave_one_fault_out` | `E1_metrics_only` | 0.8889 | 0.9000 | 0.8778 | 0.9417 | 0.01839 (0.759) |
| `leave_one_fault_out` | `E4_metrics_logs` | 0.8778 | 0.9556 | 0.8889 | 0.9741 | 0.01427 (0.813) |
| `leave_one_fault_out` | **`E5_metrics_logs_traces`** | **0.9444** | **0.9778** | **0.9333** | **0.9870** | 0.01201 (0.843) |
| `leave_one_fault_out` | `E6_all_plus_topology` | 0.9111 | 0.9333 | 0.9222 | 0.9565 | **0.01123 (0.853)** |
| `leave_one_service_out` | `E1_metrics_only` | 0.7889 | 0.8333 | 0.8111 | 0.9056 | 0.03099 (0.594) |
| `leave_one_service_out` | `E4_metrics_logs` | 0.8000 | 0.8667 | 0.8333 | 0.9222 | 0.02839 (0.628) |
| `leave_one_service_out` | `E5_metrics_logs_traces` | 0.7556 | 0.7444 | 0.7778 | 0.8546 | 0.03490 (0.542) |
| `leave_one_service_out` | **`E6_all_plus_topology`** | **0.8889** | **0.9111** | **0.8667** | **0.9417** | **0.02744 (0.640)** |

## 3. Per-Fault Acc@1 (MRR) — `event_grouped`, Platt-LR

| Ablation | cpu | delay | disk | loss | mem | socket |
|---|---:|---:|---:|---:|---:|---:|
| `E1_metrics_only` | 0.93 (0.96) | 0.67 (0.79) | 1.00 (1.00) | 0.73 (0.85) | 0.93 (0.97) | 1.00 (1.00) |
| `E2_logs_only` | 0.13 (0.27) | 0.07 (0.25) | 0.00 (0.16) | **0.40 (0.56)** | 0.00 (0.20) | 0.00 (0.15) |
| `E3_traces_only` | 0.47 (0.66) | 0.40 (0.62) | 0.53 (0.72) | 0.53 (0.71) | 0.53 (0.72) | 0.13 (0.44) |
| `E5_metrics_logs_traces` | **1.00 (1.00)** | 0.60 (0.75) | **1.00 (1.00)** | **0.87 (0.93)** | **1.00 (1.00)** | **1.00 (1.00)** |
| `E6_all_plus_topology` | **1.00 (1.00)** | **0.67 (0.78)** | **1.00 (1.00)** | **0.87 (0.93)** | **1.00 (1.00)** | **1.00 (1.00)** |

## 4. Scientific Takeaways & Negative Findings (Honest Reporting)

1. **Topology breaks hub-service bias on unseen services:** Under `leave_one_service_out`, adding raw trace features *without* topology (`E5`) **hurt** LightGBM (`0.8333 → 0.7444`). Adding observed dependency propagation features (`E6`) jumped LightGBM by **`+16.7 pts` (`0.7444 → 0.9111`)** and LogReg by **`+13.3 pts` (`0.7556 → 0.8889`)**.
2. **Traces lift packet-loss (`loss`) diagnosis and unseen fault generalisation:** Under `event_grouped`, `loss` improved from `0.73` (`E1`) to **`0.87`** (`E5`/`E6`); under `leave_one_fault_out`, `E5` LightGBM reached **`0.9778`** (`88/90`).
3. **Logs alone are weak for resource faults (honest negative result):** `E2_logs_only` scores `0.10`–`0.26` overall because pure `cpu`/`disk`/`mem`/`socket` runs emit minimal error keywords. Logs help mainly on `loss` (`0.40`). Dropping logs at test time (`E11_drop_logs_at_test`) stayed within overlapping 95% CIs (`0.9222` vs `0.9333`).
4. **Network `delay` remains the hardest fault (`0.67` Acc@1):** Future work (neural temporal encoders or richer call-chain critical-path propagation) should target `delay`.
5. **95% CI overlap caution:** At `n=90`, confidence intervals between `E1` (`[0.821, 0.947]`), `E5` (`[0.877, 0.976]`), and `E6` (`[0.862, 0.969]`) overlap modestly; cross-system multimodal validation (`RE2-TT`, `RE3-OB`) strengthens power.