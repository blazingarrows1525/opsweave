# OpsWeave: Evidence-Gated Multimodal Root-Cause Investigation Under Modality Shift and Healthy-Window False Alarms

**Author:** HaRsh Trivedi (`blazingarrows1525`) · **Version:** `v0.2.0` · **Date:** `2026-12-24`
**Repository:** https://github.com/blazingarrows1525/opsweave · **Licence:** MIT

## Abstract
Automated root-cause analysis (RCA) systems for microservice architectures often optimize top-1 accuracy under forced-choice fault benchmarks while overlooking three operational failure modes: **(i)** relative scoring causes severe false alarms on fault-free telemetry, **(ii)** modality usefulness inverts between infrastructure and code-level faults, and **(iii)** LLM narrative synthesis can hallucinate citations or echo prompt injections from untrusted logs. We present **OpsWeave**, an open-source, read-only, evidence-gated investigation platform evaluated across all `9/9` suites of `phamquiluan/RCAEval @ 8b6c06a7` (`735` real fault cases, `49.65M` Drain3 log lines, `110.71M` trace spans, `7,154` non-causal call edges) plus `735` matched pre-injection healthy placebo windows (`375` RE1 metrics-only, `360` RE2/RE3 multimodal with `25.93M` log lines and `57.34M` spans). A calibrated hybrid ranker (`M5C_tri_blend_oof_v1`) achieves `0.8917` Acc@1 (`0.9861` Acc@3, `0.7979` Brier Skill Score, `0.0069` ECE) across `360` leak-free incidents. Two finite-sample conformal healthy-window gates (`ADR-0010` and `ADR-0011`) cut metrics-only false alarms from `80.0% → 3.7%`, unsupervised multimodal blend false alarms from `60.3% → 3.3%`, and zero-shot `RE2 → RE3` calibrated `E6_lgbm` false alarms from `12.2% → 4.4%` (`16.4% → 5.6%` LOSO). Deterministic claim verification catches `15/15` injected fake claims (`0/15` disabled), and a `v2.1` post-generation safety sanitizer blocks `2/2` prompt-injection probes on local `llama3.2:3b` with `0/8` false-alarm warnings.

## 1. Introduction & Threat Model
Microservice RCA evaluations typically assume an incident contains an active fault and evaluate only `Acc@k` or `MRR`. In production SRE workflows, alerts fire during benign load shifts, partial telemetry outages drop traces or logs, and malicious user inputs appear inside log messages. OpsWeave enforces three design invariants:
1. **Correlation ≠ causation:** Observed call edges carry `is_causal=False` across schemas, APIs, and UI.
2. **Read-only investigation:** No autonomous shell execution or write actions; human analysts approve/reject paused reports via durable checkpoints (`POST /api/v1/investigations/{id}/review`).
3. **Zero silent guesses:** Relative ranking scores pass through absolute healthy-window gates, conformal uncertainty sets, and claim-to-evidence verification (`E8`) before issuing `SUPPORTED_HYPOTHESIS`.

## 2. Architecture & Data
- **Benchmark:** `phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17` (MIT): `RE1-{OB,SS,TT}` (`375` metrics-only), `RE2-{OB,SS,TT}` (`270` infra multimodal), `RE3-{OB,SS,TT}` (`90` code-level faults). Splits enforce `event_grouped` CV, leave-one-service-out (`LOSO`), leave-one-fault-out (`LOFO`), and cross-system `RE2 → RE3` zero-shot transfer.
- **Signals:** Metrics (`CUSUM`, `EWMA`, `IsolationForest`, robust z), logs (strictly in-memory Drain3, `persistence_handler=None`, JSD, unseen template ratio), traces (`(traceID, spanID)`-keyed self-duration, leaf error ratio, null `statusCode` treated as unset), and non-causal topology features (`NetworkX`).
- **Models:** `M5A` modality-gated ensemble, `M5B` GPU `CrossModalGatedMLP` (modality dropout, `<50 MiB` VRAM), `M5B-Listwise` (1-of-K softmax CE), `M5C_tri_blend_oof_v1` (live served bundle), and batched `(B, N_max, H)` GPU `CrossModalGAT` + multi-task fault-class head (`M7A`/`M7C`).
- **Agent & Serving:** Bounded 19-node LangGraph workflow with SQLite checkpointing, node timeouts/cancellation, optional non-PII OpenTelemetry tracing, FastAPI v1 (`23` OpenAPI paths, SHA-256 RBAC, `1 MiB` limit, PostgreSQL 17-tested Alembic migrations), and Next.js 16 Command Centre.

## 3. Key Empirical Findings

### 3.1 Ranking Accuracy, Modality Inversion & Missing-Trace Rescue
- **`RE1` (`375` cases):** Calibrated `M4c`/`M4b` achieve `0.8720` (`OB`), `0.9280` (`SS`), and `0.8240` (`TT`, `BSS 0.6530` vs `-0.2841` raw balanced LR); `E10` `LOSO` LGBM hits `0.8000`/`0.9280`/`0.7600`.
- **`RE2-TT` (`68` services):** `M5A_topo_safe_gated` reaches **`0.9889` (`89/90`, Acc@3 `1.0000`, MRR `0.9944`)**. Dropping traces (`E11`) collapses `E6_lgbm` to `0.2667`, while modality-dropout `M5B_listwise` achieves **`0.7556`** (`M5B` GPU `0.7222`).
- **Modality inversion (`RE2-OB → RE3-OB`):** Logs alone (`E2_logs_only` LGBM) score `0.2556` on infra faults (`RE2-OB`) yet jump to **`0.8667`** zero-shot on code-level faults (`RE3-OB`), where metrics collapse on `f4` (`0.00–0.17`) and traces collapse to `0.1000`.
- **Live served `M5C_tri_blend_oof_v1` (`360` cases):** Overall Acc@1 **`0.8917`** (`[0.8553, 0.9197]`), Acc@3 **`0.9861`**, MRR **`0.9361`**, BSS **`0.7979`**, ECE **`0.006949`**. *(Caveat: `RE3-TT` `M5B_listwise` `1.0000` spans only `2` target services: `ts-auth-service`, `ts-route-service`.)*

### 3.2 Conformal Uncertainty & Batched CrossModalGAT (`M6`–`M7`)
- **Split-conformal `LAC` (`M5B_listwise`, `M6A`):** At `target=0.90`, `RE2` coverage is `0.9111` (`sz=0.974`, `95.9%` singletons) but drops to `0.8000` zero-shot on `RE3` (`-11.1 pts`). `NexCP` shift adjustment (`M7B`, `Kish ESS = 48.77/270`, `tv_adj = 0.08`) restores `0.9889` (`sz=2.733`) at `target=0.90` but explodes to `sz=24.567` at `target=0.95`, whereas `30 → 60` `RE3` recalibration achieves `0.9000` (`sz=1.317`) and `0.9833` (`sz=2.017`).
- **`CrossModalGAT` (`M7A`/`M7C`, `48.8 s`, `22.7–163.9 MiB` VRAM):** `re2ob_eg` `0.9444` (Acc@3 `1.0000`, `fault_acc 0.2889`), `re2tt_eg` `0.9444` (**`fault_acc 0.6556`**, `3.9×` random over 6 classes), `re2ob → re3ob` `0.9333` (Acc@3 `1.0000`), `pooled RE2 → RE3` `0.8111`.

### 3.3 Healthy-Window False-Alarm Suppression (`ADR-0010`, `ADR-0011` & Sparse JSD)
| Regime & Gate | False Alarms (Before → After) | Faults Answered | Acc@1 when Answering |
|---|---|---:|---:|
| `RE1` metrics-only (`n=375`, `ADR-0010`) | `80.0% (300/375) → 3.7% (14/375)` | `49.1% → 40.0%` | `90.2% → 94.0%` |
| `RE2+RE3` blend (`n=360`, `ADR-0010`) | `60.3% (217/360) → 3.3% (12/360)` | — | — |
| `RE2 → RE3` `E6_lgbm` (`n=90`, `ADR-0011`) | `12.2% (11/90) → 4.4% (4/90)` | `62.2%` | `69.6%` |
| `LOSO` `E6_lgbm` (`n=360`, `ADR-0011`) | `16.4% (59/360) → 5.6% (20/360)` | `87.5% (315/360)` | `94.6%` |

**Sparse-log JSD saturation (`experiments/evaluation/sparse_jsd_ablation_v1/results.json`):** On `720` windows (`360` placebo + `360` fault), `21.7%` of healthy incidents saturate at `JSD = 1.000` (`RE3-TT`: `70.0%`). Masking services with `<10` logs in either window cuts healthy saturation to **`0.0%`**, lowers placebo `p95` from `1.0000 → 0.2325`, and raises healthy-vs-faulty AUROC from **`0.6123 → 0.6730`** (`RE3-SS`: `0.6494 → 0.7956`; `RE3-TT`: `0.5922 → 0.6933`; `RE3-OB`: `1.0000`).

### 3.4 Retrieval, Claim Verification & Local LLM Safety
- **Embedded Qdrant + `all-MiniLM-L6-v2` (`v3`, `cos >= 0.30`):** R@1 `0.9444`, R@3 `1.0000`, paraphrase R@1 `0.8333`, unanswerable empty `0.8750`, `E7c` RRF Hit@3 `0.5111`.
- **Verifier (`E8` vs `E9`):** Catches `15/15` fake claims ON vs `0/15` OFF; `4/4` abstention probes pass.
- **Loopback Ollama (`v2.1` guard):** Cuts `llama3.2:3b` false-alarm warnings from `50% → 0%`, names top service `7/8`, verifies `31/31` claims, and blocks `2/2` prompt-injection probes (`xml_role_breakout` intercepted live → `deterministic` fallback).

## 4. Limitations & Open Work
1. Live Docker Compose/OpenTelemetry Demo fault-injection trials (`E12`) and container production load tests remain `NOT_MEASURED` locally (host RAM constrained; CI now validates Docker build, healthcheck, and Trivy scan).
2. `ADR-0011` (`0.746517`) is calibrated for sharp GBDT probabilities (`E6_lgbm`), not flatter `E6_platt_lr` scores (`0.3995`). Recalibration on site-specific healthy telemetry is required before production reliance.
3. Applying `min_count_per_window = 10` to `log_template_jsd` requires retraining `artifacts/m5_prod_v1/` as a `v2` feature schema.
4. Automatic cross-modality contradiction flagging remains disabled in serving because `strong_signal_threshold=0.5` is unit-unaligned across CUSUM, JSD, and trace log-ratios.

## Reproducibility
All primary tables live as tracked JSON files under `experiments/` and can be inspected without downloading raw datasets using `notebooks/exploration/01_rcaeval_coverage_and_drift.ipynb`, `notebooks/modelling/02_fusion_conformal_and_gat_summary.ipynb`, and `notebooks/evaluation/03_false_alarm_gates_and_llm_safety.ipynb`.
