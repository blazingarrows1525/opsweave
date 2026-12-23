# Changelog

All notable releases of **OpsWeave** are documented here.

## [0.1.1] — 2026-12-23

### Fixed
- Bundled `quickstart_incident/`, `quickstart_otlp/`, and `docs/runbooks/` inside the wheel (`src/opsweave/demo_data/`, `+34.8 KiB`) via `importlib.resources` so `opsweave demo` works from any working directory after `pip install`.

## [0.1.0] — 2026-12-23

### Added
- **Benchmark coverage:** All `9/9` RCAEval suites (`735/735` real failure cases, `49.65M` Drain3 log lines, `110.71M` trace spans, `7,154` non-causal call edges).
- **Models & Calibration:** `M0`/`M1`, `M4`, `M5A` (`RE2-TT 0.9889`), `M5B` GPU `CrossModalGatedMLP`, `M5B-Listwise`, `M5C_tri_blend_oof_v1` leak-free live serving (`360` cases: Acc@1 `0.8917`, Acc@3 `0.9861`, BSS `0.7979`, ECE `0.0069`), `M6A` conformal + `M7B` WCP/NexCP, `M6B` MicroRCA PPR, `M6C` PSI drift, `M7A`/`M7C` batched `CrossModalGAT` + multi-task fault-class head.
- **RAG & Agent Safety:** Hybrid BM25+TF-IDF RRF, optional embedded Qdrant + `all-MiniLM-L6-v2` dense search, bounded 19-node LangGraph workflow, deterministic verifier (`E8` `15/15` caught vs `0/15` OFF), native `system` role Ollama provider + `v2.1` post-generation safety sanitizer.
- **Open-Source Platform:** FastAPI v1 (`20` OpenAPI paths, SQLite/Alembic, RBAC, SSE, Alertmanager v4 webhook, TreeSHAP, Markdown/Slack/Discord/PagerDuty exports), Next.js 15 Command Centre (`13/13` routes), installable `opsweave` CLI (`demo`/`investigate`/`investigate-otlp`/`status`/`serve`), BYO CSV/JSONL/Parquet & OTLP/Prometheus adapters, read-only Helm v2 chart, CycloneDX 1.5 SBOM (`95` components), Dependabot, OSS templates, release workflow, and Graphify onboarding map.
