# Competitor and Literature Audit

**Date:** 2026-12-23  
**Purpose:** Ground OpsWeave's research hypothesis ("Evidence-Gated Temporal Multimodal Root-Cause Ranking") against published academic methods, benchmarks, and commercial AIOps platforms before claiming any novelty.

## 1. Published Benchmarks & Closest Research Methods

| Work / System | Venue / Status | Modality & Approach | Key Strength | Gap Relevant to OpsWeave |
|---|---|---|---|---|
| **RCAEval** (Pham et al.) | ASE 2024 v1 / WWW 2025 | 735 real failure cases across 3 microservice apps (OB, SS, TT); 11 fault types; 15+ baselines | Standardised, MIT-licensed Parquet benchmark covering metrics, logs, and traces | Benchmark harness focuses on ranking accuracy; lacks claim-level evidence verification, runbook RAG, and abstention policies |
| **BARO** (Pham et al.) | FSE 2024 | Metric-based multivariate anomaly detection + robust change-point ranking | Strong, fast, training-free baseline included in RCAEval | Metric-only; no log/trace evidence fusion or explanation verification |
| **CausalRCA** | Academic baseline (in RCAEval) | Causal discovery graph on time-series metrics | Encodes directed relationships beyond raw correlation | Sensitive to sampling, hidden confounders, and graph discovery assumptions; metric-only |
| **Eadro / DiagFusion / Nezha / TVDiag** | Academic multimodal RCA | Fuse metrics, logs, and traces via unified representations / GNNs / event graphs | Demonstrate complementary value of multimodal telemetry over single-signal baselines | Heavy model complexity/compute; rarely ship evidence-ID resolution or calibrated `INSUFFICIENT_EVIDENCE` abstention |
| **OpenRCA / OpenRCA 2.0** | Tsinghua NetMan / Microsoft / CUHK-SZ | Enterprise telemetry RCA benchmark for LLM agents | Tests multi-hop causal reasoning and highlights limits of raw long-context LLMs | Focuses on evaluating frontier LLM agents rather than compact local-hardware ML rankers + verification gates |
| **AIOpsLab** | Microsoft Research | Live cloud-ops environment for evaluating autonomous agents | Interactive fault lifecycle evaluation | Oriented toward autonomous agent action; OpsWeave v1 intentionally restricts itself to read-only investigation |
| **LogBERT** (Guo et al., arXiv:2103.04475) | IJCNN 2021 | Self-supervised Transformer over Drain-parsed log template sequences | Captures sequential anomalies in system logs (e.g. LogHub) | Log-only anomaly detection; not microservice multimodal root-cause ground truth |
| **TORAI / EventADL** | FSE 2026 (linked in RCAEval) | Recent RCAEval-ecosystem extensions | Active benchmark evolution | Full text follow-up deferred (`NOT_MEASURED`) before Phase 5 |

## 2. Commercial AIOps & Observability Platforms

| Platform | Core Mechanism | Data Ecosystem | Contrast with OpsWeave |
|---|---|---|---|
| **Dynatrace Davis AI** | Deterministic causal AI over Smartscape dependency topology | Proprietary full-stack agent | Commercial SaaS, closed engine; OpsWeave targets open-telemetry, reproducible local ML + inspectable provenance |
| **Datadog Watchdog / Bits AI** | Automated anomaly detection + LLM SRE assistant | Datadog unified agent (APM/logs/infra) | Proprietary telemetry lock-in; limited public ablation/calibration disclosure |
| **Grafana Cloud / Sift** | Federated hypothesis checks across Prometheus, Loki, Tempo, Pyroscope | OpenTelemetry / LGTM stack | Closest open-ecosystem philosophy; OpsWeave adds formal candidate ranking benchmarks + claim verification + abstention evaluation |
| **Honeycomb** | High-cardinality BubbleUp trace/event slicing | Distributed tracing / wide events | Excels at exploratory slicing; less focused on historical incident/runbook RAG + calibrated ranking models |
| **New Relic** | Entity-aware telemetry correlation + generated NRQL | Proprietary telemetry DB | SaaS; not benchmarked on open RCA datasets with claim-level citation gating |

## 3. Research Hypothesis & Positioning

OpsWeave does **not** claim novelty from combining RAG, LangGraph, and ML models. The testable research hypothesis (evaluated via ablations E0-E12) is:
1. Temporal multimodal fusion (metrics + logs + traces + topology features) improves Accuracy@1/3, MRR, and NDCG@K over single-modality baselines on incident-grouped and cross-system splits.
2. Evidence-gated claim verification + calibrated abstention reduces unsupported claims and raises precision on answered incidents when missing modalities, low margins, or conflicting signals occur.

Until verified experimentally on stored artefacts, both statements remain **hypotheses**, not claims.