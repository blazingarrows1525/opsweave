# Monitoring and Alert Response

`GET /metrics` serves Prometheus metrics and needs a `viewer` key (`X-API-Key` or `Authorization: Bearer`). Compose passes `OPSWEAVE_API_KEY_VIEWER` to Prometheus as a secret. The dashboard is `docker/grafana/dashboards/opsweave.json`; the rules are in `docker/prometheus/alerts.yml`.

The alert thresholds are starting points, not values tuned on production traffic. The Compose file validates, but Prometheus and Grafana have not been run with this configuration (`NOT_MEASURED`).

| Alert | First checks | Likely fix |
|---|---|---|
| `OpsWeaveApiDown` | `GET /api/v1/health`; container status; does the viewer key match? | Restart the API, or correct the key. A wrong key gives `401` and looks like an outage. |
| `OpsWeaveHighErrorRate` | API logs for the `request_id` in a failing response; `GET /api/v1/readiness` | Database unavailable or out of disk; otherwise roll back the last release. |
| `OpsWeaveSlowRequests` | Latency by route on the dashboard | Usually investigations; check host CPU and memory. |
| `OpsWeaveReviewsWaiting` | Investigations with status `REQUIRES_HUMAN_REVIEW` | An analyst approves or rejects each report on its page. |

## Settings

- `OPSWEAVE_RATE_LIMIT_RPM` (default `300`): requests per minute per client address. Only `/api/v1/health` is exempt.
- `OPSWEAVE_MAX_BODY_BYTES` (default 1 MiB): larger bodies get `413`.
- `OPSWEAVE_CHECKPOINT_PATH`: where paused investigations are stored. The default is the SQLite database path plus `.checkpoints`.
- `OPSWEAVE_ALERTMANAGER_WEBHOOK_SECRET` (optional, unset by default): when set, `POST /api/v1/webhooks/alertmanager` requires `X-OpsWeave-Signature-256: sha256=<hex>` computed over the raw request body bytes (constant-time `hmac.compare_digest`).

## Additional Workflow & Security Counters

- `opsweave_postmortem_ingests_total{outcome}` (`indexed` | `quarantined`): postmortem ingestion outcomes.
- `opsweave_advisory_disagreements_total`: completed investigations carrying an `ADR-0012` advisory cross-modality disagreement warning.
- `opsweave_webhook_rejections_total{reason}` (`missing_signature` | `invalid_signature`): Alertmanager webhook HMAC verification failures.

## Backup

`scripts/backup_sqlite.py` copies the main database only. Investigations waiting for review also need the `.checkpoints` file: run the script a second time with `--source` pointing at it. If that file is lost, waiting investigations cannot be resumed and must be run again.
