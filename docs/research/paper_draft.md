# OpsWeave: Evidence-Gated Multimodal Root-Cause Investigation Under Modality Shift and Healthy-Window False Alarms

**Author:** HaRsh Trivedi (`blazingarrows1525`) · **Version:** `v0.3.0` (`M16` update) · **Date:** `2026-12-24`
**Repository:** https://github.com/blazingarrows1525/opsweave · **Licence:** MIT

## Abstract
Automated root-cause analysis (RCA) systems for microservice architectures often optimize top-1 accuracy under forced-choice fault benchmarks while overlooking three operational failure modes: **(i)** relative scoring causes severe false alarms on fault-free telemetry, **(ii)** modality usefulness inverts between infrastructure and code-level faults, and **(iii)** LLM narrative synthesis can hallucinate citations or echo prompt injections from untrusted logs. We present **OpsWeave**, an open-source, read-only, evidence-gated investigation platform evaluated across all `9/9` suites of `phamquiluan/RCAEval @ 8b6c06a7` (`735` real fault cases, `49.65M` Drain3 log lines, `110.71M` trace spans, `7,154` non-causal call edges) plus `735` matched pre-injection healthy placebo windows (`375` RE1 metrics-only, `360` RE2/RE3 multimodal with `25.93M` log lines and `57.34M` spans). After masking sparse-log JSD windows (`min_count=10`, `logs_v1.2.0`), the live hybrid ranker (`M5C_tri_blend_oof_v2_jsd_min10`) achieves **`0.8972` Acc@1** (`0.9806` Acc@3, `0.9384` MRR, `0.7969` Brier Skill Score, `0.006806` ECE) across `360` leak-free incidents, and **`0.9444` Acc@1** (`0.9634` MRR) under strict leave-one-fault-out (`LOFO`) evaluation across unseen infrastructure fault classes. Finite-sample conformal healthy-window gates (`ADR-0010` and `ADR-0011`) cut metrics-only false alarms from `80.0% → 3.7%`, unsupervised multimodal blend false alarms from `60.3% → 0.56%` (`2/360` under `v2`, down from `1.11%` under `v1`), and zero-shot `RE2 → RE3` calibrated `E6_lgbm` false alarms from `12.2% → 4.4%` (`16.4% → 5.6%` LOSO on `v1`). Deterministic claim verification catches `15/15` injected fake claims (`0/15` disabled), calibrated cross-modality disagreement (`ADR-0012`) serves as a non-abstaining advisory warning (`0.0%` `RE2` placebo, `1.1%` `RE3` placebo, `8.1%` real faults with GT among leaders in `21/29`), and a `v2.1` post-generation safety sanitizer blocks `2/2` prompt-injection probes on local `llama3.2:3b` with `0/8` false-alarm warnings.

## 1. Introduction & Threat Model
Microservice RCA evaluations typically assume an incident contains an active fault and evaluate only `Acc@k` or `MRR`. In production SRE workflows, alerts fire during benign load shifts, partial telemetry outages drop traces or logs, and malicious user inputs appear inside log messages or uploaded postmortems. OpsWeave enforces three design invariants:
1. **Correlation ≠ causation:** Observed call edges carry `is_causal=False` across schemas, APIs, and UI.
2. **Read-only investigation:** No autonomous shell execution or write actions; human analysts approve/reject paused reports via durable checkpoints (`POST /api/v1/investigations/{id}/review`).
3. **Zero silent guesses:** Relative ranking scores pass through absolute healthy-window gates, conformal uncertainty sets, and claim-to-evidence verification (`E8`) before issuing `SUPPORTED_HYPOTHESIS`.

## 2. Architecture & Data
- **Benchmark:** `phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17` (MIT): `RE1-{OB,SS,TT}` (`375` metrics-only), `RE2-{OB,SS,TT}` (`270` infra multimodal), `RE3-{OB,SS,TT}` (`90` code-level faults). Splits enforce `event_grouped` CV, leave-one-service-out (`LOSO`), leave-one-fault-out (`LOFO`), and cross-system `RE2 → RE3` zero-shot transfer.
- **Signals:** Metrics (`CUSUM`, `EWMA`, `IsolationForest`, robust z), logs (strictly in-memory Drain3, `persistence_handler=None`, sparse-masked JSD `min_jsd_window_count=10` in `logs_v1.2.0`, unseen template ratio), traces (`(traceID, spanID)`-keyed self-duration, leaf error ratio, null `statusCode` treated as unset), and non-causal topology features (`NetworkX`).
- **Models:** `M5A` modality-gated ensemble, `M5B` GPU `CrossModalGatedMLP` (modality dropout, `<50 MiB` VRAM), `M5B-Listwise` (1-of-K softmax CE), `M5C_tri_blend_oof_v2_jsd_min10` (live served bundle, `m5_prod_v1` retained for reproduction), batched `(B, N_max, H)` GPU `CrossModalGAT` + multi-task fault-class head (`M7A`/`M7C`/`M16`), and `M5D` equal-weight quad-blend challenger (`M16`, not promoted).
- **Agent & Serving:** Bounded 19-node LangGraph workflow with SQLite checkpointing, node timeouts/cancellation, optional non-PII OpenTelemetry tracing, `ADR-0012` advisory disagreement warnings, FastAPI v1 (`24` OpenAPI paths, SHA-256 RBAC, `1 MiB` limit, PostgreSQL 17-tested Alembic migrations), and Next.js 16 Command Centre.

## 3. Key Empirical Findings

### 3.1 Ranking Accuracy, Modality Inversion & Sparse-JSD `v2` (`M5C v2`)
- **`RE1` (`375` cases):** Calibrated `M4c`/`M4b` achieve `0.8720` (`OB`), `0.9280` (`SS`), and `0.8240` (`TT`, `BSS 0.6530` vs `-0.2841` raw balanced LR); `E10` `LOSO` LGBM hits `0.8000`/`0.9280`/`0.7600`.
- **`RE2-TT` (`68` services):** `M5A_topo_safe_gated` reaches **`0.9889` (`89/90`, Acc@3 `1.0000`, MRR `0.9944`)**. Dropping traces (`E11`) collapses `E6_lgbm` to `0.2667`, while modality-dropout `M5B_listwise` achieves **`0.7556`** (`M5B` GPU `0.7222`).
- **Modality inversion (`RE2-OB → RE3-OB`):** Logs alone (`E2_logs_only` LGBM) score `0.2556` on infra faults (`RE2-OB`) yet jump to **`0.8667`** zero-shot on code-level faults (`RE3-OB`), where metrics collapse on `f4` (`0.00–0.17`) and traces collapse to `0.1000`.
- **Sparse-JSD `v2` (`m5_prod_oof_v2`, `360` cases):** Masking services with `<10` logs in either window (`logs_v1.2.0`) lifted `M5C_tri_blend` Acc@1 from **`0.8917 → 0.8972`** (`+0.0055`), zero-shot `RE3` from **`0.7667 → 0.7889`** (`RE3-TT` `0.9000 → 0.9667`), MRR **`0.9361 → 0.9384`**, and `ECE-10` by `-0.000143`, while keeping `Acc@1|answered = 0.9957`. Tradeoffs: `RE2-SS` `0.9000 → 0.8889`, `Acc@3` `0.9861 → 0.9806`, and `E6_lgbm` LOSO FA `0.0500 → 0.0528`. *(Caveat: `RE3-TT` spans only `2` target services: `ts-auth-service`, `ts-route-service`.)*

### 3.2 Conformal Uncertainty, `CrossModalGAT` Quad-Blend & `LOFO` (`M6`–`M16`)
- **Split-conformal `LAC` (`M5B_listwise`, `M6A`):** At `target=0.90`, `RE2` coverage is `0.9111` (`sz=0.974`, `95.9%` singletons) but drops to `0.8000` zero-shot on `RE3` (`-11.1 pts`). `NexCP` shift adjustment (`M7B`, `Kish ESS = 48.77/270`, `tv_adj = 0.08`) restores `0.9889` (`sz=2.733`) at `target=0.90` but explodes to `sz=24.567` at `target=0.95`, whereas `30 → 60` `RE3` recalibration achieves `0.9000` (`sz=1.317`) and `0.9833` (`sz=2.017`).
- **`CrossModalGAT` quad-blend & `LOFO` (`M16`, `135.6–163.84 MiB` peak VRAM, `274.1 s`):**
  - On `360` cases, `p_tri_v2` remained highest Acc@1 (`0.8972`, MRR `0.9384`) vs `p_quad_v3` (`0.8917`, MRR `0.9356`, BSS `0.8151` — **not promoted**).
  - Neural rankers alone (`p_listwise` **`0.8222`**, BSS `0.8557`, ECE `0.001015`; `p_gat` **`0.8111`**, BSS `0.8215`, ECE `0.002770`) dramatically outperformed tabular `p_lgbm` (`0.6778`) and `p_platt_lr` (`0.3444`) on zero-shot `RE3`, while `p_lgbm_gat` hit the highest `RE3` Acc@3 (`0.9889`).
  - Under strict `LOFO` (`270` `RE2` cases, unseen infra fault class), **`p_tri_v2` achieved `0.9444` Acc@1** (MRR `0.9634`), beating `p_quad_v3` (`0.9259`), `p_listwise` (`0.9222`), `p_lgbm` (`0.9185`), and `p_gat` (`0.9037`), with packet `loss` (`0.7333–0.8667`) and `delay` (`0.8222–0.9111`) remaining the hardest unseen fault classes.

### 3.3 Healthy-Window False-Alarm Suppression & Advisory Disagreement (`ADR-0010`–`ADR-0012`)
| Regime & Gate | False Alarms (Before → After) | Faults Answered | Acc@1 when Answering |
|---|---|---:|---:|
| `RE1` metrics-only (`n=375`, `ADR-0010`) | `80.0% (300/375) → 3.7% (14/375)` | `49.1% → 40.0%` | `90.2% → 94.0%` |
| `RE2+RE3` blend (`n=360`, `ADR-0010`, `v1 → v2`) | `60.3% → 1.11% (v1) → 0.56% (2/360, v2)` | — | `63.2% (v1) → 61.6% (v2)` |
| `RE2 → RE3` `E6_lgbm` (`n=90`, `ADR-0011`) | `12.2% (11/90) → 4.4% (4/90)` | `62.2%` | `69.6%` |
| `LOSO` `E6_lgbm` (`n=360`, `ADR-0011`, `v1`) | `16.4% (59/360) → 5.6% (20/360)` | `87.5% (315/360)` | `94.6%` |

- **Sparse-log JSD saturation:** On `720` windows, `21.7%` of healthy incidents saturated at `JSD = 1.000` (`RE3-TT`: `70.0%`). Masking `<10` logs/window cut healthy saturation to **`0.0%`**, lowered placebo `p95` from `1.0000 → 0.2325`, and lifted healthy-vs-faulty AUROC from **`0.6123 → 0.6730`** (`RE3-SS`: `0.6494 → 0.7956`; `RE3-TT`: `0.5922 → 0.6933`; `RE3-OB`: `1.0000`).
- **Calibrated cross-modality disagreement (`ADR-0012`):** Legacy unaligned `0.5` fired on `7.8%` (`28/360`) placebo windows and `31.7%` (`114/360`) real faults. Calibrated `q99` + `0.2` margin (`cusum_max > 17572.5`, `log_template_jsd > 0.4985`, `trace_self_p95_log_ratio > 0.6502`, fitted on `RE2` quiet `n=245`) fired on **`0.0%` (`0/270`) `RE2` placebo** and **`1.1%` (`1/90`) `RE3` placebo** vs **`8.1%` (`29/360`) real faults** where ground truth was among the disagreeing leaders in **`21/29` (`72.4%`)** — falsifying forced `CONFLICTING_EVIDENCE` abstention and justifying a non-abstaining advisory warning.

### 3.4 Retrieval, Postmortem Ingestion, Claim Verification & Local LLM Safety
- **Hybrid lexical/TF-IDF RAG with calibrated unanswerable floor (`M16`, `51`-chunk corpus):** Default `rrf_hybrid` floors (`BM25 > 3.5`, `TF-IDF > 0.105`, applied when `required_tag is None`) lift `unanswerable_empty_rate` on `retrieval_benchmark.json` (`v2`) and `retrieval_benchmark_v3.json` (`v3`) from **`0.625 → 1.000 (8/8 rejected)`** with zero recall loss (`v2` `R@1=1.0000`, `v3` `R@1=0.8889`). On `postmortems_v1`, `combined_51` hits `R@1=1.0000` (`unanswerable_empty_rate=0.0` due to generic `"loss"` token overlap with `RB-NET-LOSS-001`; `1.0` on postmortem-only corpus). Whole-document prompt-injection quarantine rejects `3/3` poisoned chunks (`0` indexed, `secret_persisted_on_disk=false`, `injected_chunk_retrieved=false`).
- **Embedded Qdrant + `all-MiniLM-L6-v2` (`v3`, `cos >= 0.30`):** R@1 `0.9444`, R@3 `1.0000`, paraphrase R@1 `0.8333`, unanswerable empty `0.8750`, `E7c` RRF Hit@3 `0.5111`.
- **Verifier (`E8` vs `E9`):** Catches `15/15` fake claims ON vs `0/15` OFF; `4/4` abstention probes pass.
- **Loopback Ollama (`v2.1` guard):** Cuts `llama3.2:3b` false-alarm warnings from `50% → 0%`, names top service `7/8`, verifies `31/31` claims, and blocks `2/2` prompt-injection probes (`xml_role_breakout` intercepted live → `deterministic` fallback).

## 4. Limitations & Open Work
1. Live Docker Compose/OpenTelemetry Demo fault-injection trials (`E12`) and container production load tests remain `NOT_MEASURED` locally (host RAM constrained; CI validates Docker build, healthcheck, Trivy scan, and live-backend Playwright E2E).
2. `ADR-0011` (`0.746517` on `v1`, `0.735435` on `v2`) is calibrated for sharp GBDT probabilities (`E6_lgbm`), not flatter `E6_platt_lr` scores or `CrossModalGAT`/`p_quad_v3`. Running `p_gat` over the `360` placebo windows with observed edges remains `NOT_MEASURED`.
3. `p_platt_lr` boosts in-domain `RE2` (`0.9333`) but collapses on zero-shot `RE3` (`0.3444`). Evaluating shift-aware blend gating (nested CV) is open future work.
4. `docs/postmortems/` contains benchmark-derived lab summaries, not production outages. Semantic overlap on `"loss"` in `combined_51` motivates evaluating a compact dense/cross-encoder reranker.

## Reproducibility
All primary tables live as tracked JSON files under `experiments/` and can be inspected without downloading raw datasets (`docs/experiment_reports/milestone_13_jsd_v2_postmortems_and_contradictions.md`, `milestone_16_quad_blend_lofo_and_rag_floor.md`, and `notebooks/`).
