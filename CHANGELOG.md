# Changelog

All notable releases of **OpsWeave** are documented here.

## [0.2.0] — 2026-12-24

### Added
- **Multimodal false-alarm replay (`E12-offline-multimodal`, `360` cases):** `25.93M` Drain3 log lines and `57.34M` trace spans across `RE2-{OB,SS,TT}` and `RE3-{OB,SS,TT}`. Unsupervised blend false alarms fell `60.3% → 3.3%` under `ADR-0010`.
- **Calibrated quiet-window floor (`ADR-0011`):** `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517` (fitted on `RE2` quiet windows `n=245`, `alpha=0.05`) cuts zero-shot `RE2 → RE3` `E6_lgbm` false alarms `12.2% → 4.4%` and LOSO `16.4% → 5.6%` (`87.5%` fault coverage, `94.6%` Acc@1; `M5C OOF` `95.1%` Acc@1).
- **Inline telemetry upload API (`POST /api/v1/investigations/from-telemetry`, `analyst`):** Supports `tabular` (CSV/JSONL) and `otlp` (Prometheus + OTLP/JSON) parsed in ephemeral temp dirs with concurrency-safe incident upsert (`8/8` concurrent `201`).
- **Admin retention purge (`POST /api/v1/admin/retention/purge`),** bounded rate-limit bucket eviction (`4,096` cap), optional non-PII OpenTelemetry node tracing (`OPSWEAVE_OTEL_ENABLED=false` default across `19` nodes), and in-process API load benchmark (`experiments/evaluation/api_load_smoke_v1/`).
- **PostgreSQL 17 CI job (`postgres-migrations`):** Verified Alembic `upgrade head` / `compare_metadata` / `downgrade base` parity on live PostgreSQL 17 (`CI #22` green).
- **Evaluation UI:** Added `E12-offline-multimodal (360 cases)` + `ADR-0011` table on `/evaluation` and refreshed static demo snapshot (`v0.2.0`).
- Healthy-window abstention gate. On `375` fault-free windows (metrics only), false alarms fell from `80.0%` to `3.7%`; answers on real faults fell from `49.1%` to `40.0%`.
- Investigations can pause for an analyst and resume through `POST /api/v1/investigations/{id}/review`, with approve and reject controls in the UI.
- `/metrics` endpoint, four Prometheus alert rules and a Grafana dashboard.
- Request body limit (`OPSWEAVE_MAX_BODY_BYTES`, default 1 MiB).
- Browser, mobile and accessibility tests, mobile navigation, and dependency vulnerability checks in CI.

### Changed
- Next.js 16, React Flow 13, ECharts 6 and lucide-react 1.
- `/api/v1/health` is exempt from the rate limit.

### Fixed
- Gaps in uploaded telemetry are no longer read as zeros.
- Claims fail when they quote numbers missing from their evidence, or evidence from another incident.
- Validation errors use the standard error format and never echo input.
- Quickstart ground-truth labels name the injected service instead of copying the model's answer.
- Migration `0002` adds the incident status index that migrations never created. Databases created by the app already have it.

## [0.1.1] — 2026-12-23

### Fixed
- Bundled `quickstart_incident/`, `quickstart_otlp/`, and `docs/runbooks/` inside the wheel (`src/opsweave/demo_data/`, `+34.8 KiB`) via `importlib.resources` so `opsweave demo` works from any working directory after `pip install`.

## [0.1.0] — 2026-12-23

### Added
- **Benchmark coverage:** All `9/9` RCAEval suites (`735/735` real failure cases, `49.65M` Drain3 log lines, `110.71M` trace spans, `7,154` non-causal call edges).
- **Models & Calibration:** `M0`/`M1`, `M4`, `M5A` (`RE2-TT 0.9889`), `M5B` GPU `CrossModalGatedMLP`, `M5B-Listwise`, `M5C_tri_blend_oof_v1` leak-free live serving (`360` cases: Acc@1 `0.8917`, Acc@3 `0.9861`, BSS `0.7979`, ECE `0.0069`), `M6A` conformal + `M7B` WCP/NexCP, `M6B` MicroRCA PPR, `M6C` PSI drift, `M7A`/`M7C` batched `CrossModalGAT` + multi-task fault-class head.
- **RAG & Agent Safety:** Hybrid BM25+TF-IDF RRF, optional embedded Qdrant + `all-MiniLM-L6-v2` dense search, bounded 19-node LangGraph workflow, deterministic verifier (`E8` `15/15` caught vs `0/15` OFF), native `system` role Ollama provider + `v2.1` post-generation safety sanitizer.
- **Open-Source Platform:** FastAPI v1 (`20` OpenAPI paths, SQLite/Alembic, RBAC, SSE, Alertmanager v4 webhook, TreeSHAP, Markdown/Slack/Discord/PagerDuty exports), Next.js 15 Command Centre (`13/13` routes), installable `opsweave` CLI (`demo`/`investigate`/`investigate-otlp`/`status`/`serve`), BYO CSV/JSONL/Parquet & OTLP/Prometheus adapters, read-only Helm v2 chart, CycloneDX 1.5 SBOM (`95` components), Dependabot, OSS templates, release workflow, and Graphify onboarding map.
