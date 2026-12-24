# OpsWeave: Evidence-Gated Multimodal Root-Cause Investigation Under Modality Shift and Healthy-Window False Alarms

**Author:** HaRsh Trivedi (`blazingarrows1525`) · **Version:** `v0.4.0` draft (`M16–M20`) · **Date:** `2026-12-24`
**Repository:** https://github.com/blazingarrows1525/opsweave · **Licence:** MIT

## Abstract
Automated root-cause analysis (RCA) systems for microservice architectures often optimize top-1 accuracy under forced-choice fault benchmarks while overlooking three operational failure modes: **(i)** relative scoring causes severe false alarms on fault-free telemetry, **(ii)** modality usefulness inverts between infrastructure and code-level faults, and **(iii)** LLM narrative synthesis can hallucinate citations or echo prompt injections from untrusted logs or postmortems. We present **OpsWeave**, an open-source, read-only, evidence-gated investigation platform evaluated across all `9/9` suites of `phamquiluan/RCAEval @ 8b6c06a7` (`735` real fault cases, `49.65M` Drain3 log lines, `110.71M` trace spans, `7,154` non-causal call edges) plus `735` matched pre-injection healthy placebo windows (`375` RE1 metrics-only, `360` RE2/RE3 multimodal with `25.93M` log lines and `57.34M` spans). After masking sparse-log JSD windows (`min_count=10`, `logs_v1.2.0`), our baseline tri-blend (`M5C_tri_blend_oof_v2_jsd_min10`) achieves `0.8972` Acc@1 (`0.9384` MRR, `0.7969` BSS) and `0.9444` strict leave-one-fault-out (`LOFO`) Acc@1. Adding a fault-independent 7-feature baseline/schema `k-NN (k=5)` shift gate (`OOF AUROC = 0.9721`, zero labels or fault-amplitude metrics) drops `Platt-LR` weight under shift (`0.35*LGBM + 0.65*Listwise`) and reaches **`0.9056` Acc@1** (`0.9437` MRR, `0.8336` Brier Skill Score, `0.9333` `RE2` OOF, `0.8222` zero-shot `RE3`). Under dual-gate healthy-window calibration (`ADR-0010`, `ADR-0011`, `ADR-0013`), metrics-only false alarms drop `80.0% → 3.7%`, unsupervised multimodal blend false alarms drop `60.3% → 0.56%` (`2/360`), `M5C v2` hits `PL_RE2=1.11%` / `PL_RE3=3.33%` (`RE3 Acc@1|ans=91.67%`), and `k-NN`-gated `drop_lr` reaches `PL_RE2=1.48%` / `PL_RE3=5.56%` while raising `RE3` fault coverage from `40.00% → 66.67%` (`91.67%` Acc@1|ans). Dense Qdrant retrieval (`all-MiniLM-L6-v2`, `cos >= 0.35`) rejects `17/17` (`100%`) unanswerable queries across runbook and postmortem benchmarks (`R@3=1.0000`), deterministic claim verification catches `15/15` injected fake claims, `ADR-0012` cross-modality disagreement acts as a non-abstaining advisory warning, and a `v2.1` output guard blocks `2/2` prompt-injection probes on local `llama3.2:3b`.

## 1. Introduction & Threat Model
Microservice RCA evaluations typically assume an incident contains an active fault and evaluate only `Acc@k` or `MRR`. OpsWeave enforces three invariants:
1. **Correlation ≠ causation:** Observed call edges carry `is_causal=False` across schemas, APIs, and UI.
2. **Read-only investigation:** No autonomous shell execution or write actions; human analysts approve/reject paused reports via durable checkpoints (`POST /api/v1/investigations/{id}/review`).
3. **Zero silent guesses:** Relative ranking scores pass through absolute healthy-window gates, conformal uncertainty sets, and claim-to-evidence verification (`E8`) before issuing `SUPPORTED_HYPOTHESIS`.

## 2. Architecture & Data
- **Benchmark:** `phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17` (MIT): `RE1-{OB,SS,TT}` (`375` metrics-only), `RE2-{OB,SS,TT}` (`270` infra multimodal), `RE3-{OB,SS,TT}` (`90` code-level faults). Splits enforce `event_grouped` CV, `LOSO`, `LOFO`, and cross-system `RE2 → RE3` zero-shot transfer.
- **Signals:** Metrics (`CUSUM`, `EWMA`, `IsolationForest`, robust z), logs (in-memory Drain3, `persistence_handler=None`, sparse-masked JSD `min_jsd_window_count=10` in `logs_v1.2.0`), traces (`(traceID, spanID)`-keyed self-duration, leaf error ratio, null `statusCode` unset), and non-causal `NetworkX` call edges.
- **Models:** `M5A` modality-gated ensemble, `M5B` GPU `CrossModalGatedMLP`, `M5B-Listwise` (1-of-K softmax CE), `M5C_tri_blend_oof_v2_jsd_min10`, batched GPU `CrossModalGAT` + multi-task head (`M7A`/`M7C`/`M16`), `M5D` quad-blend challenger (`M16`, not promoted), and `M5E_knn_gated_oof_v3_jsd_min10` (`M19`/`M20` `SchemaKnnShiftGate`).
- **Agent & Serving:** Bounded 19-node LangGraph workflow with SQLite checkpointing, node timeouts/cancellation, optional non-PII OpenTelemetry tracing, `ADR-0012` advisory disagreement warnings, `ADR-0013` dual-gate thresholds, FastAPI v1 (`24` OpenAPI paths, SHA-256 RBAC, optional Alertmanager HMAC-SHA256 verification, Prometheus workflow/security counters, `1 MiB` limit, PostgreSQL 17-tested Alembic migrations), and Next.js 16 Command Centre.

## 3. Key Empirical Findings

### 3.1 Ranking Accuracy, Modality Inversion, Sparse-JSD `v2` & Schema `k-NN` Shift Gating (`M13–M20`)
- **`RE1` (`375` cases):** Calibrated `M4c`/`M4b` achieve `0.8720` (`OB`), `0.9280` (`SS`), and `0.8240` (`TT`, `BSS 0.6530` vs `-0.2841` raw balanced LR); `E10` `LOSO` LGBM hits `0.8000`/`0.9280`/`0.7600`.
- **`RE2-TT` (`68` services):** `M5A_topo_safe_gated` reaches **`0.9889` (`89/90`)**. Dropping traces (`E11`) collapses `E6_lgbm` to `0.2667`, while modality-dropout `M5B_listwise` achieves **`0.7556`**.
- **Modality inversion (`RE2-OB → RE3-OB`):** Logs alone (`E2_logs_only` LGBM) score `0.2556` on infra faults (`RE2-OB`) yet jump to **`0.8667`** zero-shot on code-level faults (`RE3-OB`).
- **Sparse-JSD `v2` (`360` cases):** `M5C_tri_blend` Acc@1 lifted `0.8917 → 0.8972`, zero-shot `RE3` `0.7667 → 0.7889` (`RE3-TT` `0.9000 → 0.9667`; *caveat: `2` target services*), `ECE-10` `-0.000143`.
- **Schema `k-NN` shift gating (`M19`, `360` cases):** Naive clipped `|z|` across all E6 features failed (`AUROC=0.6066`). Restricting `k-NN (k=5)` strictly to **7 pre-injection baseline/schema features** (`n_metrics`, `log_norm_count`, `trace_norm_spans`, `topo_in_degree`, `topo_out_degree`, `has_logs`, `has_traces` + pool size) lifted `RE2`-vs-`RE3` **`OOF AUROC = 0.9721`** (`RE2` flag `OB=8.89% / SS=2.22% / TT=2.22%`; `RE3` `100%`). All three gated blends reached **`0.9056` Acc@1**:

| Model (`360` leak-free cases) | `360` Acc@1 | `360` MRR | `360` BSS | `RE2` OOF (`270`) | `RE3` ZS (`90`) |
|---|---:|---:|---:|---:|---:|
| `p_tri_v2` (`M5C v2`) | `0.8972` | `0.9384` | `0.7969` | `0.9333` | `0.7889` |
| `p_quad_v3` (`M5D` + `CrossModalGAT`, not promoted) | `0.8917` | `0.9356` | `0.8151` | `0.9222` | `0.8000` |
| `p_neural_only` (`0.5*Listwise + 0.5*GAT`) | `0.8917` | `0.9327` | `0.8456` | `0.9148` | `0.8222` |
| **`p_knn_gated_drop_lr` (`0.35*LGBM + 0.65*Listwise` when shifted)** | **`0.9056`** | **`0.9437`** | **`0.8336`** | **`0.9333`** | **`0.8222`** |

### 3.2 Conformal Uncertainty, `LOFO` & Multi-Task Ablation (`M6–M18`)
- **Split-conformal `LAC` (`M6A`/`M7B`):** `RE2` coverage `0.9111` (`sz=0.974`) drops to `0.8000` zero-shot on `RE3`; `NexCP` restores `0.9889` (`sz=2.733`) at `target=0.90` but explodes at `0.95` (`sz=24.567`), whereas `30 → 60` `RE3` recalibration hits `0.9000` (`sz=1.317`) and `0.9833` (`sz=2.017`).
- **Strict `LOFO` (`270` `RE2` cases, unseen infra fault class):** `p_tri_v2` achieved **`0.9444` Acc@1** (`MRR 0.9634`), beating `p_platt_lr` (`0.9407`), `p_quad_v3` (`0.9259`), `p_listwise` (`0.9222`), `p_lgbm` (`0.9185`), and `p_gat` (`0.9037`). Dropping `CrossModalGAT`'s auxiliary fault head (`mt_weight=0.0` vs `0.25`, `M18c`) lifted unseen packet `loss` Acc@1 `0.7333 → 0.7556` (`delay` unchanged `0.8222`).

### 3.3 Dual-Gate Healthy-Window False-Alarm Suppression & Advisory Disagreement (`ADR-0010–0013`)
| Policy (`M18b`/`M19b` Rule A: `quiet_thr=0.746517`) | `min_top` | `PL_RE2` (`270`) | `PL_RE3` (`90`) | `RE2` Ans (`Acc@1\|Ans`) | `RE3` Ans (`Acc@1\|Ans`) |
|---|---:|---:|---:|---:|---:|
| `p_lgbm` (`E6_lgbm`) | `0.7362` | `4.44%` | `4.44%` | `88.52%` (`95.40%`) | `45.56%` (`70.73%`) |
| `p_listwise` (softmax-only) | `0.7567` | `5.93%` | **`13.33%`** | `88.52%` (`97.49%`) | `70.00%` (`98.41%`) |
| `p_gat` (softmax-only) | `0.7958` | `5.56%` | **`8.89%`** | `85.93%` (`97.41%`) | `42.22%` (`94.74%`) |
| **`p_tri_v2` (`M5C v2`)** | **`0.4693`** | **`1.11%`** | **`3.33%`** | **`88.15%` (`98.32%`)** | **`40.00%` (`91.67%`)** |
| **`p_knn_gated_drop_lr` (`M5E v3`)** | **`0.5909`** | **`1.48%`** | `5.56%` | **`88.15%` (`98.32%`)** | **`66.67%` (`91.67%`)** |

- **Critical self-correction (`ADR-0013`):** Lowering `quiet_calibrated_min_top_score` to `0.4693` weakens protection on healthy windows (Rule B: `PL_RE2=6.67%`, `PL_RE3=13.33%`; Rule C: `5.56%`/`11.11%`). Keeping `quiet_calibrated_min_top_score=0.746517` while applying model-aware `min_top_score` (`0.4693` for `v2`, `0.590887` for `v3`) preserves strict suppression.
- **Sparse-log JSD & `ADR-0012`:** Masking `<10` logs/window cut healthy JSD saturation `21.7% → 0.0%` (`AUROC 0.6123 → 0.6730`). Calibrated `q99+0.2` disagreement fired on `0.0%` `RE2` placebo and `1.1%` `RE3` placebo vs `8.1%` real faults (GT among leaders in `21/29`), supporting non-abstaining advisory warnings.

### 3.4 Retrieval, Postmortem Ingestion, Claim Verification & Local LLM Safety
- **Lexical hybrid RAG (`M16`, `51`-chunk corpus):** `CALIBRATED_RRF_MIN_BM25=3.5` / `TFIDF=0.105` (when `required_tag is None`) lifted `v2`/`v3` unanswerable rejection `0.625 → 1.000 (8/8)` with zero recall loss (`v2 R@1=1.0`, `v3 R@1=0.8889`).
- **Dense Qdrant + `all-MiniLM-L6-v2` (`M18a`, `cos >= 0.35`):** Cosine gap on `postmortems_v1` is `+0.3109` (`0.5610–0.7756` answerable vs `0.2501` unanswerable), eliminating the lexical `"loss"` false positive. `rrf_bm25_qdrant_cos_35` achieved **`17/17` (`100%`) unanswerable rejection** and **`R@3=1.0000`** across all three benchmarks (`qdrant_dense_cos_35` paraphrase `R@1=0.8333`); `4/4` adversarial poison chunks quarantined (`poison_doc_retrieved=false`).
- **Verifier & Ollama (`v2.1` guard):** Catches `15/15` fake claims ON (`0/15` OFF), cuts `llama3.2:3b` false-alarm warnings `50% → 0%`, verifies `31/31` claims, and blocks `2/2` prompt-injection probes.

## 4. Remaining Limitations & Honest Scope
1. Live local Docker Compose/OpenTelemetry Demo fault-injection trials (`E12`) remain `NOT_MEASURED` locally (host RAM constrained; CI validates Docker build, healthcheck, Trivy scan, and live-backend Playwright E2E).
2. `SchemaKnnShiftGate` relies on static pre-injection reference baselines (`RE2`); production deployments need periodic baseline refreshes so benign scaling does not lock systems into shifted mode.
3. `docs/postmortems/` contains benchmark-derived lab summaries, not production outages.

## Reproducibility
All primary tables live as tracked JSON files under `experiments/` and can be inspected without raw datasets via `docs/experiment_reports/milestone_13_*.md` through `milestone_20_*.md` and `notebooks/`.
