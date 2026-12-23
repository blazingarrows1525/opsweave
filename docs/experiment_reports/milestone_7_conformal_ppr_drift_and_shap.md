# Milestone 7 — Split Conformal Prediction, MicroRCA PPR, PSI Feature Drift & Native TreeSHAP

**Date:** 2026-12-23  
**Artefact:** `experiments/evaluation/m6_conformal_ppr_drift_v1/results.json` (`sha256 = f6cf59ca554698a5e19bc8af2307408c98ac678a038f4eacd054817b252cc835`)  
**Coverage:** All `360` leak-free served multimodal cases (`270` `RE2` OOF + `90` `RE3` zero-shot `RE2→RE3`) and `240` graph-enabled cases (`7,154` non-causal call edges).

## 1. `M6A` — Split / Cross-Conformal Prediction Sets (`LAC`)

Calibrated on `RE2` (`n=270` cross-conformal) and stress-tested on zero-shot `RE3` code-fault OOD shift (`n=90`):

| Model | Target | `q̂` (`RE2`) | `RE2` Empirical Cov | `RE2` Avg Set Size | Singleton % | `RE3` OOD Cov | `RE3` Avg Set Size |
|---|---|---|---|---|---|---|---|
| `M5B_listwise_mlp` | `0.90` | `0.52974` | **`0.9111`** | **`0.974`** | **`95.9%`** | `0.8000` (`-11.1 pts`) | `0.889` |
| `M5B_listwise_mlp` | `0.95` | `0.80897` | **`0.9593`** | **`1.156`** | **`87.8%`** | `0.9000` (`-5.9 pts`) | `1.256` |

- **Takeaway:** In-domain coverage guarantees hold cleanly with ~1-service shortlists (`95.9%` singletons at `target=0.90`), while `RE3` code-fault OOD shift breaks exchangeability (`-5.9` to `-11.1 pts`), confirming recalibration is required after major application shifts.

## 2. `M6B` — MicroRCA-Style Call-Graph Personalized PageRank (Unsupervised)

| Suite | `M1c_cusum` | Multimodal Seed (no graph) | `PPR Forward` | `PPR Reverse` | `PPR Undirected` |
|---|---|---|---|---|---|
| `RE2-OB` (`13` svcs) | `0.8111` | `0.6111` | **`0.8556`** | `0.2222` | `0.0667` |
| `RE2-TT` (`68` svcs) | `0.5778` | **`0.7333`** | `0.5333` | `0.1222` | `0.4000` |
| `RE3-OB` (`13` svcs) | `0.5667` | **`0.7333`** | **`0.7333`** | `0.2667` | `0.1333` |
| `RE3-TT` (`68` svcs) | `0.1333` | `0.1000` | `0.0667` | `0.0000` | `0.0000` |

- **Takeaway:** Forward caller→callee diffusion helps dense `13`-service `RE2-OB` (`+24.5 pts` over raw multimodal seed, `+4.5 pts` over CUSUM), but naive diffusion smears anomaly mass on `68`-service `RE2-TT` (`0.7333 → 0.5333`) — explaining why learned topology-normalized `E6`/`M5C` rankers jump to **`0.9556–0.9889`**.

## 3. `M6C` — `RE2 → RE3` Feature Drift (`PSI`) & `M5C` Error Audit

| Modality | Features | Mean PSI | Max PSI | High Drift (`≥0.25`) |
|---|---|---|---|---|
| `topo` (most stable!) | `12` | **`0.0724`** | `0.1915` | **`0`** |
| `traces` | `11` | `0.1034` | `0.3336` | `2` |
| `logs` | `11` | `0.1414` | **`1.0976`** (`log_norm_count`) | `1` |
| `metrics` | `35` | `0.1476` | `0.9273` (`n_metrics`) | `5` |

- **Hard-Failure Audit (`M5C_tri_blend`, `360` cases):** `39` `Acc@1` misses (`RE2-OB:5`, `RE2-SS:9`, `RE2-TT:4`, `RE3-OB:8`, `RE3-SS:10`, `RE3-TT:3`), **only `5` `Acc@3` misses**. Infra misses cluster in `delay` (`6`) and `loss` (`7`) (`0` `cpu` misses!); code-fault misses cluster in `f4` (`9`) and `f3` (`7`).

## 4. Product & Safety Upgrades

- **Native LightGBM TreeSHAP (`pred_contrib=True`):** Served live via `GET /api/v1/investigations/{id}/attribution` (zero extra deps) and rendered as an ECharts bar chart on `/investigations/[id]`.
- **Post-Mortem Export:** `GET /api/v1/investigations/{id}/export?format=markdown|json` with download button in UI (`is_causal=False` disclaimer, verified claims, conformal sets, TreeSHAP drivers).
- **Live Drift API:** `GET /api/v1/monitoring/drift` (`19` OpenAPI paths total).
- **LLM `v2.1` Output Safety Guard:** Deterministic post-generation filter in `OllamaLocalProvider` intercepts destructive shell commands and echoed `"PWNED"` markers, falling back cleanly to `DeterministicGroundedSynthesizer`.
