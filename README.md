# OpsWeave — Evidence-Gated Multimodal Incident Intelligence

OpsWeave is an evidence-gated, reproducible root-cause investigation platform for distributed microservice systems. It aligns operational telemetry, detects anomalies, ranks root-cause candidate services, and (in later phases) pairs hybrid RAG and claim-level verification inside a bounded LangGraph workflow.

> **Project status:** Milestone 1 (Phases 0–3 + Phase 4 metrics-only baseline). Backend API and frontend UI are intentionally deferred under the model-first development policy.

## Core Design Principles

- **Model-first development:** Data contracts, canonical schemas, baselines, and leakage-audited evaluations precede API and UI implementation.
- **Evidence over confidence:** Unmeasured metrics are marked `NOT_MEASURED`; later verification phases enforce abstention (`INSUFFICIENT_EVIDENCE`).
- **Correlation is not causation:** Ranked candidates reflect statistical/ML evidence, not proven causal certainty.
- **Hardware-aware:** Designed for a laptop workstation with an NVIDIA RTX 3060 Laptop GPU (6144 MiB VRAM shared with display) and ~15.25 GiB system RAM.

## Repository Layout

- `docs/` — Research audits, hardware report, architecture & ADRs, data dictionary, risk register, threat model, experiment reports.
- `configs/` — YAML configs for dataset revisions, ingestion, and modeling experiments.
- `data/manifests/` — Tracked dataset inventory, SHA-256 provenance manifests, and split manifests.
- `data/raw/`, `data/interim/`, `data/processed/` — Gitignored local data lifecycle directories.
- `src/opsweave/` — Installable Python package (`src` layout).
- `scripts/` — Reproducible CLI entry points for environment inspection, download, validation, preprocessing, and evaluation.
- `tests/` — Unit, property-based (Hypothesis), contract, security, regression, and integration tests.

## Quick Start (Milestone 1)

Requires `uv` and Python 3.12 (see [docs/operations/local_setup.md](docs/operations/local_setup.md)).

```bash
uv sync --locked
uv run python scripts/inspect_environment.py
uv run python scripts/download_datasets.py --config configs/data/rcaeval_re1ob.yaml
uv run python scripts/validate_dataset.py --config configs/data/rcaeval_re1ob.yaml
uv run python scripts/preprocess_telemetry.py --config configs/data/rcaeval_re1ob.yaml
uv run python scripts/evaluate_model.py --config configs/models/m0_m1_metrics_baseline.yaml
uv run pytest
```

## Licence

OpsWeave source code is MIT-licensed ([LICENSE](LICENSE)). External datasets (RCAEval: MIT; LogHub: academic research licence with required citations; OpenTelemetry Demo: Apache-2.0) retain their original licences.