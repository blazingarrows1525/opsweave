# Deployment & Recovery Guide (Phase 11)

## Docker Compose Profiles
- `core`: PostgreSQL 17, Qdrant 1.13.4, OpsWeave FastAPI (`docker compose --profile core up --build`)
- `observability`: OpenTelemetry Collector, Prometheus, Loki, Tempo, Grafana (`--profile observability`)
- `full-demo`: `core` + `observability` + Next.js Frontend (`--profile full-demo`)

> **Hardware note:** Local Docker daemon was stopped during development; Compose manifests are prepared and resource-capped (`mem_limit`), while live container execution awaits Docker Desktop startup with sufficient RAM headroom.

## Backup & Rollback
- **SQLite backup (local dev):** `uv run python scripts/backup_sqlite.py` (runs online backup + `PRAGMA integrity_check`). Investigations waiting for review live in a separate `.checkpoints` file; see [monitoring_and_alerts.md](monitoring_and_alerts.md#backup).
- **PostgreSQL is not ready to use:** the driver is not installed and no migration has been run against it. The API uses SQLite by default, also in Compose.
- **PostgreSQL backup (once enabled):** `pg_dump -Fc opsweave > backup.dump`; restore via `pg_restore --clean -d opsweave backup.dump`.
- **Rollback:** Pin previous container image tag, revert database schema cleanly if additive migration changed, verify `/api/v1/health` and `/api/v1/readiness`.

## Production Hosting Separation
- **Frontend:** Vercel or Node 22 container host.
- **API & DB:** Container platform / VPS with TLS edge proxy, firewall, and secrets injected via environment.
- **Optional Local GPU LLM:** Separate GPU host or private loopback/VPN endpoint — never expose unauthenticated Ollama to the public internet.