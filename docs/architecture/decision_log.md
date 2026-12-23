# Architecture Decision Log

| ADR | Date | Title | Status | Summary |
|---|---|---|---|---|
| [ADR-0001](decisions/ADR-0001-python-and-uv.md) | 2026-12-23 | Python 3.12 and `uv` lockfile | Accepted | Use CPython 3.12 + `uv` for wheel compatibility. |
| [ADR-0002](decisions/ADR-0002-rcaeval-subset-and-split-strategy.md) | 2026-12-23 | RE1-OB subset & grouped splits | Accepted | Pin HF revision `8b6c06a7`, download RE1-OB (30.64 MiB), enforce grouped CV. |
| [ADR-0003](decisions/ADR-0003-modular-monolith-no-premature-infra.md) | 2026-12-23 | Modular monolith & minimal deps | Accepted | Defer Kafka, Redis, Neo4j, K8s, PyTorch, API, UI until gates pass. |
| [ADR-0004](decisions/ADR-0004-gpu-budget-and-model-first.md) | 2026-12-23 | Hardware budget & CPU-first M1 | Accepted | Respect 2.67 GiB free RAM & ~4.5 GiB free VRAM. |
| [ADR-0005](decisions/ADR-0005-metric-baseline-methodology.md) | 2026-12-23 | Metrics-only baseline protocol | Accepted | Evaluate on ALL observed entities + secondary infra-filtered diagnostic. |