# OpsWeave — Evidence-Gated Multimodal Incident Intelligence

OpsWeave is an evidence-gated, reproducible root-cause investigation platform for distributed microservice systems. It aligns multimodal operational telemetry (metrics, Drain3-parsed logs, trace spans, and observed NetworkX dependency graphs), ranks root-cause candidates with calibrated classical/ML models, and orchestrates read-only hybrid RAG + claim-level verification inside a bounded 19-node LangGraph workflow with a Next.js 15 Command Centre UI.

> **Project status:** Phases 0–12 implemented and verified locally (`495` real RCAEval cases on disk, `465` indexed in the FastAPI SQLite store, `32/32` pytest passing, `mypy --strict` clean, Next.js standalone build clean with `0` warnings). Live Docker Compose, OTel Demo, Ollama GPU LLM, and PyTorch neural fusion (`M5B`) remain `NOT_MEASURED` pending stopped local daemons — see [docs/research/final_research_report.md](docs/research/final_research_report.md).

## Key Verified Results

| Benchmark / Probe | Best Model / Setting | Verified Metric | Source Artefact |
|---|---|---|---|
| `RE1-OB` (`125` cases, pool `13.45`) | `M4c` Platt-LR (`event_grouped`) | Acc@1 **`0.8720`**, MRR `0.9161`, BSS `0.7224`, ECE `0.0112` | `experiments/metrics/re1ob_m0_m1_v1/results.json` |
| `RE1-SS` (`125` cases, pool `15.01`) | `M4b` LightGBM (`event_grouped`) | Acc@1 **`0.9280`**, MRR `0.9539`, BSS `0.8052`, ECE `0.0094` | `experiments/metrics/re1ss_m0_m1_v1/results.json` |
| `RE1-TT` (`125` cases, pool `64.00`) | `M4c` Platt-LR (`event_grouped`) | Acc@1 **`0.8240`**, MRR `0.8938`, BSS **`0.6530`** (vs `-0.2841` raw LR) | `experiments/metrics/re1tt_m0_m1_v1/results.json` |
| `E10` Zero-shot LOSO (`34` feats) | `M4b` LightGBM | `OB` `0.8000` / `SS` `0.9280` / `TT` `0.7600` | `experiments/metrics/e10_cross_system_re1/results.json` |
| `RE2-OB` (`90` cases, multimodal) | `E5` LGBM / `E6` Platt-LR | `E5` **`0.9444`** (LOFO **`0.9778`**); `E6` LOSO **`0.9111`** (+16.7 pts from topo) | `experiments/fusion/re2ob_full_v1/results.json` |
| `RE2-OB -> RE3-OB` (`30` code faults) | `E2` Logs LGBM / `E6` Platt-LR | `E2` **`0.8667`** (`f4=0.83`); `E6` **`0.7667`** (within-RE3 `0.8667`) | `experiments/fusion/re3ob_v1/ood_transfer_results.json` |
| Verifier (`E8` ON vs `E9` OFF) | `15` injected fake claims | Catch rate **`1.0000`** ON vs `0.0000` OFF; **`4/4`** abstentions | `experiments/retrieval/phase7_8_eval_v1/results.json` |

> **Honest baselines:** `E7` group-excluded historical retrieval scored `same_fault_hit@3 = 0.0000` (`same_service_hit@3 = 0.9889`) with service-name-only queries; runbook unanswerable empty rate is `0.5000`. All `is_causal=False` graph edges represent observed call dependencies, never causal certainty.

## Core Safety & Design Principles

- **Read-only investigation v1:** No shell execution, no production writes, no autonomous remediation.
- **No silent egress:** `OPSWEAVE_ALLOW_REMOTE_LLM=false` by default; `OllamaLocalProvider` is loopback-only; `LANGCHAIN_TRACING_V2` unset.
- **Model-first & provenance-tracked:** Every headline metric links to a SHA-256-hashed `experiments/*/results.json` artefact; unmeasured items are explicitly labelled `NOT_MEASURED`.

## Repository Layout

- `docs/` — Research synthesis, model/dataset cards, ADRs (`ADR-0001`–`0009`), threat model, OpenAPI contract, runbooks (`8` files), experiment reports.
- `src/opsweave/` — Installable Python package: ingestion, preprocessing, detectors, Drain3 logs, trace spans, NetworkX graph, fusion, hybrid RAG, verifier, LangGraph workflow, SQLAlchemy/Alembic persistence, FastAPI v1.
- `frontend/` — Next.js 15 / React 19 / TypeScript / Tailwind / ECharts / React Flow Command Centre (`10` routes, `output: "standalone"`).
- `docker/` & `compose.yaml` — Multi-profile Docker/observability setup (`core`, `observability`, `full-demo`).
- `scripts/` & `tests/` — Reproducible CLI runners + `32` unit, property, contract, security, and real-data integration tests.

## Quick Start

### Backend API (`http://127.0.0.1:8000`)

```bash
uv sync --locked
uv run ruff check src tests scripts
uv run mypy src/opsweave
uv run pytest -v
uv run python scripts/run_api.py
```

### Frontend UI (`http://127.0.0.1:3000`)

```bash
cd frontend
npm ci
npm run typecheck
npm run dev        # local development
# For production standalone builds:
# npm run build && node .next/standalone/server.js
```

## Licence

OpsWeave source code is MIT-licensed ([LICENSE](LICENSE)). External datasets (RCAEval: MIT; LogHub: academic research licence; OpenTelemetry Demo: Apache-2.0) retain their original licences.
