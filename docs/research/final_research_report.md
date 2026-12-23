# OpsWeave — Final Research & Engineering Synthesis Report (Phases 0–12)

**Date:** 2026-12-23  
**Repository:** OpsWeave (`main`, MIT License)  
**Benchmark Pin:** `phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17` (MIT)  
**Hardware Envelope:** Windows 11 Build 26300, AMD Ryzen 7 6800H (8C/16T), `15.25 GiB` RAM (`1.54–2.67 GiB` free idle), NVIDIA RTX 3060 Laptop GPU (`6144 MiB` total / `4359 MiB` free display-attached, driver `621.47`, `nvcc 12.6.20`).  
**Scope Policy:** Read-only investigation assistant v1; no shell execution, no production writes, no autonomous remediation, `OPSWEAVE_ALLOW_REMOTE_LLM=false` default.

---

## 1. Executive Summary

OpsWeave implements an end-to-end, evidence-gated multimodal root-cause investigation platform across **495 real microservice failure cases** (~1.10 GiB raw, 42.9M+ canonical metric rows, 17.15M+ log lines, 39.2M+ trace spans) spanning three systems (`Online Boutique`, `Sock Shop`, `Train Ticket`), infrastructure faults (`cpu`, `disk`, `mem`, `delay`, `loss`, `socket`), and code-level faults (`f1`–`f5`):

- **Metrics-only baselines & cross-system transfer (`RE1-OB`, `RE1-SS`, `RE1-TT`, `E10`):** Sequential change-point detection (`M1c_cusum`) outperforms MAD/EWMA/IsolationForest on all three topologies (`0.7120`, `0.8560`, `0.6000` Acc@1 on 13.45 / 15.01 / 64.00 entity pools). Platt-calibrated Logistic Regression rescues extreme-imbalance `RE1-TT` (`1/64` base rate) from negative Brier Skill Score (`-0.2841` → **`+0.6530`**, `ECE 0.002500`). Zero-shot `leave_one_system_out` LightGBM achieves `0.8000` (`RE1-OB`), `0.9280` (`RE1-SS`), and `0.7600` (`RE1-TT`).
- **Multimodal fusion + topology (`RE2-OB`, 90 cases, `E1`–`E6`, `E11`):** Combining metrics, Drain3 log features, trace span anomalies, and observed NetworkX dependency propagation (`is_causal=False`) reaches **`0.9444`** Acc@1 (`E5` LightGBM, `event_grouped`), **`0.9778`** (`88/90`) under `leave_one_fault_out`, and **`0.9222`** (Brier `0.01317`, BSS `0.827`) for `E6` Platt-LR. Adding topology jumps `leave_one_service_out` LightGBM by **`+16.7 pts`** (`0.7444` → **`0.9111`**), breaking hub-service bias.
- **Zero-shot code-level OOD transfer (`RE2-OB -> RE3-OB`, 30 cases):** Modality dominance **inverts** under unseen code faults: `E1` metrics drops to `0.6667` (`f4 = 0.17`), `E3` traces collapses to `0.1000`, while **`E2_logs_only` (Drain3 + LightGBM) surges to `0.8667` (`Acc@3 = 1.0000`, `MRR = 0.9333`, `f4 = 0.83`)**. Within-`RE3-OB` `E6` Platt-LR reaches `0.8667` (`BSS = 0.728`).
- **Hybrid RAG, bounded LangGraph, verifier & abstention gates:** `19`-node checkpointed LangGraph orchestrating read-only telemetry retrieval, runbook search (`31` chunks / `8` runbooks), group-excluded historical retrieval (`90` cases), deterministic grounded synthesis, and strict claim-level verification. Verifier ON (`E8`) catches **`15/15` (`1.0000`)** fabricated claims vs `0/15` (`1.0000` escape) with Verifier OFF (`E9`); **`4/4`** abstention probes pass (`DATA_QUALITY_FAILURE`, `INSUFFICIENT_EVIDENCE`, `CONFLICTING_EVIDENCE`, `LOW_CONFIDENCE`).
- **Full-stack delivery (Phases 9–11):** FastAPI v1 modular monolith (`16` OpenAPI paths, SQLite + Alembic `0001_initial_schema`, RBAC, rate limit, CORS, SSE, security headers), Next.js 15 / React 19 / TypeScript / ECharts / React Flow Command Centre (`10` routes, `0` build warnings), and Docker Compose/observability configs (unexecuted due to stopped Docker daemon).

---

## 2. Provenance & Source Artefacts (SHA-256)

| Artefact | Bytes | SHA-256 |
|---|---:|---|
| `experiments/metrics/re1ob_m0_m1_v1/results.json` | 76,948 | `e0511c024ffee4429d249c5f2081156f8e402c6817e44e8257cf60f8ebce890c` |
| `experiments/metrics/re1ss_m0_m1_v1/results.json` | 76,861 | `ab5b88b4e435a211275d54d1c0f1ada23322d373b8b8228d0f02fb22e6c6afc0` |
| `experiments/metrics/re1tt_m0_m1_v1/results.json` | 76,935 | `736dd83eb75d26d385add0c3f6bd6d518b89e6226273a421560f7014610b54d1` |
| `experiments/metrics/e10_cross_system_re1/results.json` | 136,203 | `6bd709acfd09800641cd7e9e96d80af1229c3105af1585f1224f6af2e652c5ee` |
| `experiments/fusion/re2ob_full_v1/results.json` | 316,765 | `50ee4fa9ba0d56ff1c9fab62751c9af1d003fe3ef80c2f27750034465062a189` |
| `experiments/fusion/re3ob_v1/ood_transfer_results.json` | 51,734 | `de165c7fa0e927500ff727d2681fd2ba3a4f4a5cf16f2dcdc34732963fe5be2b` |
| `experiments/retrieval/phase7_8_eval_v1/results.json` | 3,656 | `3513e6dea218ec55dbf415e84ae28cf27189fa5565b96260e0b06c0b3077fb90` |

Detailed per-phase tables live in:
- [milestone_1_re1ob_metrics_baseline.md](../experiment_reports/milestone_1_re1ob_metrics_baseline.md)
- [milestone_2_e10_cross_system_re1.md](../experiment_reports/milestone_2_e10_cross_system_re1.md)
- [milestone_2_re2ob_multimodal.md](../experiment_reports/milestone_2_re2ob_multimodal.md)
- [milestone_2_re3ob_ood.md](../experiment_reports/milestone_2_re3ob_ood.md)
- [milestone_3_phase7_8_rag_langgraph.md](../experiment_reports/milestone_3_phase7_8_rag_langgraph.md)
- [model_cards.md](model_cards.md)

---

## 3. Verification Status (Executed on 2026-12-23)

| Check | Result |
|---|---|
| `uv run ruff check src tests scripts` | Passed (`All checks passed!`) |
| `uv run ruff format --check src tests scripts` | Passed (`79 files already formatted`) |
| `uv run mypy src/opsweave` (`strict=true`) | Passed (`Success: no issues found in 57 source files`) |
| `uv run pytest -v` | Passed (`32 passed in 8.73s` — unit, Hypothesis, contract, security, real-data integration) |
| `frontend` `npm run typecheck` (`tsc --noEmit`) | Passed (exit 0) |
| `frontend` `npm run build` (`next build`, standalone) | Passed (`12/12` static/dynamic routes, `0` warnings) |
| Live full-stack E2E smoke (`run_api.py` + Next.js `:3000`) | Passed: `/health`, `/readiness` (`465` incidents indexed), `/system/status`, raw & URL-encoded `incident_id`, `POST` real `RE2-OB` investigation (`inv-3fb632ec38eb`, `SUPPORTED_HYPOTHESIS`, top-1 `ob:checkoutservice`, `4` verified claims, `9` evidence items), `/evidence`, `/timeline`, `/topology`, `/events` SSE, `/models` (`7`), `/knowledge/search`, CORS preflight, security headers, and all `10` UI routes HTTP `200` (`x-powered-by=None`) |
| `alembic upgrade head` & `scripts/backup_sqlite.py` | Passed (`0001_initial_schema`, `PRAGMA integrity_check = ok`) |

---

## 4. Honest Gaps & `NOT_MEASURED` Items

- **Live Docker Compose execution & OpenTelemetry Demo (`E12` no-fault trials):** **`NOT_MEASURED`** — Docker `29.9.3` CLI is installed, but daemon was stopped and free RAM (`1.54–2.67 GiB`) was tight for multi-container OTel Demo.
- **Local GPU generative LLM (Ollama `2B`–`4B`) token/s & VRAM benchmark:** **`NOT_MEASURED`** — Ollama `0.40.14` client is installed, server was not running; `OllamaLocalProvider` loopback adapter is wired and ready once started.
- **PyTorch `cu126` neural fusion (`M5B`) & modality-gated router:** **`NOT_MEASURED`** — deferred until classical baselines and system verification completed (RTX 3060 `4359 MiB` free VRAM).
- **Dense vector store (Qdrant + compact sentence-transformers):** **`NOT_MEASURED`** — active hybrid RAG uses Okapi BM25 + TF-IDF cosine + Reciprocal Rank Fusion (`RRF`).
- **Historical fault-type retrieval (`E7`):** Honest baseline `same_fault_hit@1/@3 = 0.0000` (`same_service_hit@3 = 0.9889`) because queries currently use service names only while `_event_group` excludes same-event repetitions.
- **Seeded DB vs raw disk count:** `seed_real_incidents()` indexes `465` cases (`RE1-OB/SS/TT` `375` + `RE2-OB` `90`); `30` `RE3-OB` code-fault cases sit on disk and are exercised by `evaluate_re3ob_ood.py` (not yet seeded into the API table).
- **Headless browser visual E2E (Playwright render/console/screenshot audit):** **`NOT_MEASURED`** in this session (HTTP `200` SSR verified across all 10 routes; Python `playwright` package not installed in `.venv`).
- **GitHub remote push & live Actions CI run:** **`NOT_MEASURED`** (no remote configured; `.github/workflows/ci.yml` includes both Python `quality` and Node 22 `frontend` jobs).
- **`/api/v1/models` summary metadata:** returns `null` for `generated_at_utc`, `dataset`, `incident_count` on nested multimodal/retrieval JSON schemas (hashes & paths are populated accurately).
- **Arize Phoenix tracing:** not installed (`Elastic-2.0` non-OSI source-available licence noted in `framework_selection.md`).

---

## 5. Recommended Next Steps (Post-Sleep User Actions)

1. Start Docker Desktop → run `docker compose --profile core up --build` (and `--profile observability` / `--profile full-demo` when RAM permits) to validate live containers and run `E12` no-fault OTel Demo trials.
2. Start Ollama locally + pull a `2B`–`4B` quantised model (e.g., `qwen2.5:3b`) → benchmark token/s, VRAM, and verifier catch rate vs `DeterministicGroundedSynthesizer`.
3. Seed `RE3-OB` (`30` cases) into `seed_real_incidents()`, encode anomaly signatures into historical RAG queries (lifting `E7` `same_fault_hit@3`), and parse nested metadata fields in `list_models_and_experiments()`.
4. Configure real `git config user.name` / `user.email`, add a GitHub remote, and push to trigger live Actions CI (`quality` + `frontend` jobs).
