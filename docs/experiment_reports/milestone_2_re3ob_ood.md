# Experiment Report — RE3-OB Code-Level Faults & Zero-Shot OOD Transfer (`RE2-OB -> RE3-OB`)

- **Experiment ID:** `exp_re2ob_to_re3ob_ood_transfer_v1`
- **Source Dataset:** `RE3-OB` (`phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17`, MIT)
- **Scale:** `30` code-level fault cases (`f1`–`f5`, non-uniform service × fault grid), `392` candidate rows (`13.07` mean observed entities), `2,095,206` log lines (in-memory Drain3), `4,755,090` trace spans, `270` observed call edges, `0` prompt-injection hits
- **Extraction Time:** `97.86 s` (peak RSS `517.27 MiB` at case 25)
- **Artefact Hashes:** `features_sha256 = AE541E30E0F9A948D8E1022904C803E008457CA5DF5E9E0F6E17C2A1432A97FA`, `edges_sha256 = 371097D535CB413CD5B72D1E65F0209E4032403B415E0C5B181D30C584D8451F`
- **Source Artefact:** `experiments/fusion/re3ob_v1/ood_transfer_results.json`

## Zero-Shot Transfer: Trained on `RE2-OB` Infra Faults → Tested on `RE3-OB` Code Faults

| Ablation | Model | Acc@1 | Acc@3 | MRR | f1 | f2 | f3 | f4 | f5 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `E1_metrics_only` | LogReg | 0.5667 | 0.8667 | 0.7111 | 0.33 | 1.00 | 1.00 | 0.00 | 0.83 |
| `E1_metrics_only` | LightGBM | 0.6667 | 1.0000 | 0.8167 | 0.44 | 1.00 | 1.00 | 0.17 | 1.00 |
| `E1_metrics_only` | Platt-LR | 0.6000 | 0.8667 | 0.7450 | 0.44 | 1.00 | 1.00 | 0.00 | 0.83 |
| **`E2_logs_only`** | **LightGBM** | **0.8667** | **1.0000** | **0.9333** | **0.67** | **1.00** | **1.00** | **0.83** | **1.00** |
| `E2_logs_only` | Platt-LR | 0.6333 | 0.8000 | 0.7556 | 0.33 | 1.00 | 0.67 | 0.50 | 1.00 |
| `E3_traces_only` | LogReg / LightGBM | 0.1000 | 0.1667 / 0.1000 | 0.2851 / 0.2400 | 0.33 | 0.00 | 0.00 | 0.00 | 0.00 |
| `E5_metrics_logs_traces` | Platt-LR | 0.6667 | 0.8000 | 0.7639 | 0.56 | 1.00 | 1.00 | 0.00 | 1.00 |
| **`E6_all_plus_topology`** | **Platt-LR** | **0.7667** | **1.0000** | **0.8556** | **0.56** | **1.00** | **1.00** | **0.50** | **1.00** |

**Within-`RE3-OB` `event_grouped` CV (`E6`, Platt-LR):** Acc@1 = **`0.8667`** `[0.7032, 0.9469]`, Acc@3 = **`1.0000`**, MRR = **`0.9167`**, NDCG@5 = **`0.9377`**, Brier = **`0.019225`** (BSS `0.728`), ECE = **`0.026027`**.

## Key Empirical Finding: True Modality Complementarity
- On **`RE2-OB` (infra faults)**, `E2_logs_only` LightGBM scored **`0.2556`** while `E1_metrics_only` scored **`0.9000`**.
- On **`RE3-OB` (code-level faults, zero-shot)**, the ranking **inverts**: `E1_metrics_only` collapses on `f4` (`0.00`–`0.17`), `E3_traces_only` collapses to `0.1000`, and **`E2_logs_only` (Drain3 + LightGBM) jumps to `0.8667` (`f4 = 0.83`, `Acc@3 = 1.0000`)**.
- **Limitation:** Sample size `n = 30` yields wide Wilson CIs; results motivate a modality-aware gating/routing layer in future neural/ensemble fusion (Phase 5B).