# Architecture Decision Log

| ADR | Date | Title | Status | Summary |
|---|---|---|---|---|
| [ADR-0001](decisions/ADR-0001-python-and-uv.md) | 2026-12-23 | Python 3.12 and `uv` lockfile | Accepted | Use CPython 3.12 + `uv` for wheel compatibility. |
| [ADR-0002](decisions/ADR-0002-rcaeval-subset-and-split-strategy.md) | 2026-12-23 | RE1-OB subset & grouped splits | Accepted | Pin HF revision `8b6c06a7`, download RE1-OB (30.64 MiB), enforce grouped CV. |
| [ADR-0003](decisions/ADR-0003-modular-monolith-no-premature-infra.md) | 2026-12-23 | Modular monolith & minimal deps | Accepted | Defer Kafka, Redis, Neo4j, K8s, PyTorch, API, UI until gates pass. |
| [ADR-0004](decisions/ADR-0004-gpu-budget-and-model-first.md) | 2026-12-23 | Hardware budget & CPU-first M1 | Accepted | Respect 2.67 GiB free RAM & ~4.5 GiB free VRAM. |
| [ADR-0005](decisions/ADR-0005-metric-baseline-methodology.md) | 2026-12-23 | Metrics-only baseline protocol | Accepted | Evaluate on ALL observed entities + secondary infra-filtered diagnostic. |
| [ADR-0006](decisions/ADR-0006-re2ob-multimodal-and-graph-design.md) | 2026-12-23 | RE2-OB multimodal & graph | Accepted | Alias `frontendservice->frontend`, per-service masks, `drain3` + `networkx`, Rep 1 first. |
| [ADR-0007](decisions/ADR-0007-graph-storage-networkx.md) | 2026-12-23 | Graph storage: NetworkX + SQL | Accepted | Defer Neo4j until measured scale requires it. |
| [ADR-0008](decisions/ADR-0008-langgraph-and-local-llm-policy.md) | 2026-12-23 | LangGraph & local-only synthesis | Accepted | 19-node bounded graph, deterministic grounded default, loopback-only optional Ollama. |
| [ADR-0009](decisions/ADR-0009-api-persistence-and-auth.md) | 2026-12-23 | FastAPI, SQLAlchemy & RBAC | Accepted | SQLite dev / PostgreSQL prod, hashed API-key RBAC failing closed outside dev. |
| [ADR-0010](decisions/ADR-0010-healthy-window-gate.md) | 2026-12-23 | Healthy-window gate | Accepted | Abstain when metrics stay inside the range seen on fault-free windows. |
| [ADR-0011](decisions/ADR-0011-multimodal-quiet-window-calibration.md) | 2026-12-23 | Multimodal quiet-window confidence floor | Accepted | Require `p1 > 0.746517` on calibrated multimodal scores when metrics are quiet (RE2->RE3 FA `12.2% -> 4.4%`). |
| [ADR-0012](decisions/ADR-0012-sparse-jsd-masking-and-advisory-disagreement.md) | 2026-12-24 | Sparse-JSD masking & advisory disagreement | Accepted | Mask `<10`-log windows (`logs_v1.2.0`); calibrated `q99+0.2` disagreement warns without abstaining (`0.0%` `RE2` placebo, GT in `21/29`). |
| [ADR-0013](decisions/ADR-0013-dual-gate-and-tri-blend-floor.md) | 2026-12-24 | Dual-gate floor semantics (`M5C v2` / `M5E v3`) | Accepted | Keep `QUIET_CALIBRATED_MIN_TOP_SCORE=0.746517`; apply model-aware `min_top_score` (`0.4693` for `v2`, `0.590887` for `v3`). |
