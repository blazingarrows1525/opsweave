# Framework Selection & Compatibility Matrix

**Date:** 2026-12-23  
**Python target:** `>=3.12,<3.14` (local uv CPython `3.12.13`)  
**Rule:** Every package must justify its responsibility. Install only packages required for the active milestone.

## Milestone 1 — Installed Now (`pyproject.toml`)

| Layer | Package | Audited PyPI | Licence | Responsibility |
|---|---|---|---|---|
| Env / Lock | `uv` | 0.11.17 (local) | Apache-2.0 / MIT | Venv, `uv.lock` reproducibility |
| Validation | `pydantic` | 2.14.4 (`>=3.10`) | MIT | Canonical schemas & boundary checks |
| Settings | `pydantic-settings` | 2.16.4 (`>=3.11`) | MIT | Typed env/config loading |
| Config | `pyyaml` | 6.0.5 (`>=3.10`) | MIT | YAML experiment/data configs |
| Logging | `structlog` | 26.1.0 (`>=3.10`) | Apache-2.0 / MIT | Structured JSON/console logs |
| Columnar | `pyarrow` | 27.0.0 (`>=3.11`) | Apache-2.0 | Typed Parquet IO |
| Dataframes | `polars` | 2.2.0 (`>=3.11`) | MIT | Bounded/lazy transforms |
| Interop | `pandas` | 3.1.2 (`>=3.11`) | BSD-3-Clause | sklearn/LightGBM/HF interop (pandas 3 `str` dtype) |
| Numerical | `numpy` / `scipy` | scipy 1.18.1 (`>=3.12`) | BSD-3-Clause | Detectors & CIs (drives Python `>=3.12`) |
| Classical ML | `scikit-learn` | 1.10.0 (`>=3.12`) | BSD-3-Clause | IsolationForest, LogReg, grouped CV, calibration |
| Boosting | `lightgbm` | 4.7.0 (`>=3.10`) | MIT | Tabular candidate ranker (CPU-fast) |
| Dataset Hub | `huggingface-hub` | 2.8.0 (`>=3.10`) | Apache-2.0 | Pinned SHA download |
| Dev/QA | `pytest`, `pytest-cov`, `hypothesis`, `ruff`, `mypy` | 9.2.0 / 7.1.0 / 6.177.3 / 0.17.8 / 2.5.0 | MIT / MIT / MPL-2.0 / MIT / MIT | Tests, property checks, lint, strict typing |

## Phase 4–9 Installed (`pyproject.toml` / `uv.lock`)

| Phase | Package | Installed Version | Licence | Responsibility / Security Note |
|---|---|---|---|---|
| Phase 4 (M2) | `drain3` | 0.9.11 | MIT | In-memory log template mining (`persistence_handler=None` to block `jsonpickle==1.5.1` deserialisation risk) |
| Phase 6 | `networkx` | 3.7 | BSD-3-Clause | Observed directed call graph (`is_causal=False`) |
| Phase 8 | `langgraph` / `langgraph-checkpoint-sqlite` / `langchain-core` | 1.3.6 / 3.2.0 / 1.9.6 | MIT | 19-node bounded checkpointed investigation graph (pulls transitive `langsmith==0.18.2`; tracing disabled by default via unset `LANGCHAIN_TRACING_V2`) |
| Phase 9 | `fastapi` / `uvicorn` / `sqlalchemy` / `alembic` / `httpx` | 0.168.4 / 0.58.0 / 2.1.10 / 1.20.1 / 0.29.0 | MIT / BSD | Modular monolith API, SQLite persistence + migration `0001_initial_schema`, RBAC, SSE, tests |
| Phase 10 | `next` / `react` / `three` / `@xyflow/react` / `@tanstack/react-query` | 16.5.x / 19.x / 0.188.x / 13.1.x / 5.x | MIT | 3D start page and read-only Command Centre UI (`frontend/package-lock.json`) |

| Phase 7 (optional local) | `qdrant-client==1.21.0` / `sentence-transformers==6.3.0` | 1.21.0 / 6.3.0 | Apache-2.0 | Embedded zero-Docker Qdrant + `all-MiniLM-L6-v2` (`384`-dim CUDA); kept outside core `uv.lock` |
| Phase 5 (B, optional local) | `torch==2.14.1+cu126` | 2.14.1+cu126 | BSD-3-Clause | Installed via `uv pip install` locally for RTX 3060 `M5B` GPU benchmark (`<50 MiB` peak allocated VRAM); kept outside core `uv.lock` so CPU CI stays fast |

## Still Deferred / Not Installed

| Phase | Package | Audited PyPI | Licence | Gate / Caveat |
|---|---|---|---|---|
| Phase 4 (M2) | `drain3` | 0.9.11 | MIT | Log template mining once RE2-OB ingested |
| Phase 5 (B) | `torch` (`cu126`) | 2.16.0 | BSD / Apache-2.0 | Only after classical fusion baseline; watch ~4.5 GiB free VRAM |
| Phase 6 | `networkx` | 3.7 (`>=3.12,!=3.14.1`) | BSD-3-Clause | Temporal dependency graph; Neo4j rejected for MVP |
| Phase 7 | `qdrant-client` | 1.21.0 (`>=3.11`) | Apache-2.0 | Hybrid dense+sparse retrieval |
| Phase 7 | `docling` | 2.159.1 | MIT | PDF/runbook parsing only (never raw telemetry) |
| Phase 7/8 | `ragas` | 0.4.4 | Apache-2.0 | Supplementary RAG diagnostics |
| Phase 8 | `langchain` / `langgraph` | 1.7.1 / 1.3.6 | MIT / MIT | Checkpointed bounded graph workflow |
| Phase 8 | `mlflow` | 3.19.0 | Apache-2.0 | Optional; weigh RAM vs lightweight JSON manifests |
| Phase 8 | `arize-phoenix` | 23.2.0 (`<3.16,>=3.11`) | **Elastic-2.0** | Non-OSI source-available licence; audit terms before SaaS redistribution |
| Phase 9 | `fastapi`, `sqlalchemy`, `alembic`, `psycopg`, `uvicorn`, `httpx` | 0.168.4 / 2.1.10 / 1.20.1 / 3.3.10 / 0.58.0 / 0.29.0 | MIT / MIT / MIT / LGPL-3.0 / BSD / BSD | After model & graph gates pass |

## Rejected for MVP

Haystack, LlamaIndex, CrewAI, AutoGen, Semantic Kernel, LangSmith (redundant), Neo4j, Kafka, Redis, Kubernetes (premature infra), XGBoost (deferred until LightGBM plateau shown), `RCAEval[default]` (heavy deps; implement clean audited detectors directly).