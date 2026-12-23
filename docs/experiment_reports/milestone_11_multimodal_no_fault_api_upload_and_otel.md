# Milestone Report — Multimodal False-Alarm Replay, API Telemetry Upload, OTel Tracing & PostgreSQL CI

**Date:** 2026-12-23
**Branch:** `feat/calibrated-evidence-gate` (built on `5b51ce8`)
**Evidence:** `experiments/evaluation/e12_offline_multimodal_no_fault_v1/results.json`, `experiments/evaluation/e12_offline_multimodal_no_fault_v1/calibration_summary.json`, `experiments/evaluation/api_load_smoke_v1/results.json`, `tests/integration/test_api_upload_and_retention.py`, `tests/unit/test_tracing_optional.py`, `tests/unit/test_healthy_window_gate.py`

## Summary

Executed the top five open engineering items from the [Milestone 10 specification audit](milestone_10_spec_audit_and_healthy_window_gate.md) without starting Docker (host RAM free was `1.54-1.75 GiB / 15.25 GiB`):

1. **Completed full `360`-case fault-free multimodal placebo replay (`E12-offline-multimodal`)** across `RE2-{OB,SS,TT}` and `RE3-{OB,SS,TT}` (`25,932,717` Drain3 log lines, `57,343,106` trace spans, `3,967.7 s` wall clock).
2. **Discovered and fixed the calibrated multimodal bypass ([ADR-0011](../architecture/decisions/ADR-0011-multimodal-quiet-window-calibration.md)):** added `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517` (fitted strictly on `RE2` quiet windows, `alpha = 0.05`), cutting zero-shot `RE3` false alarms from **`12.2% -> 4.4%`** and LOSO false alarms from **`16.4% -> 5.6%`** while keeping `87.5%` fault coverage and `94.6%` Acc@1 when answering (`M5C OOF`: `95.1%` Acc@1).
3. **Added inline API telemetry upload (`POST /api/v1/investigations/from-telemetry`)** supporting `tabular` (CSV/JSONL) and `otlp` (Prometheus `query_range` + OTLP/JSON), parsing in ephemeral `TemporaryDirectory()`, fixing a real concurrent-upload `IntegrityError` race discovered by the load benchmark.
4. **Added admin retention purge (`POST /api/v1/admin/retention/purge`)**, bounded rate-limit bucket eviction (`4,096` cap), optional non-PII OpenTelemetry node tracing (`OPSWEAVE_OTEL_ENABLED=false` default across all `19` LangGraph nodes), and a **PostgreSQL 17 CI migration job** (`postgres-migrations` in `.github/workflows/ci.yml`).
5. **Recorded an in-process concurrent API load smoke benchmark** (`0` HTTP `5xx` errors across all `5` routes).

## Multimodal False-Alarm Replay Results (`360` Pre-Injection Healthy Windows)

| Scope | Policy | Before ADR-0010 | After ADR-0010 (Before ADR-0011) |
|---|---|---:|---:|
| Overall (`n=360`) | Unsupervised blend | `60.3% (217/360)` | **`3.3% (12/360)`** |
| Overall (`n=360`) | `E6_lgbm` (calibrated) | `16.4% (59/360)` | `16.4% (59/360)` *(bypassed)* |
| Overall (`n=360`) | `E6_platt_lr` (calibrated) | `10.3% (37/360)` | `10.3% (37/360)` *(bypassed)* |
| Held-out `RE3` (`n=90`) | Unsupervised blend | `61.1% (55/90)` | **`5.6% (5/90)`** |
| Held-out `RE3` (`n=90`) | `E6_lgbm` / `E6_platt_lr` | `12.2% (11/90)` / `17.8% (16/90)` | `12.2%` / `17.8%` *(bypassed)* |

**Sparse-log JSD saturation finding:** `141` placebo rows across `RE2-SS` (`34`, `97.1%` with `fault<=5`), `RE2-TT` (`45`), `RE3-SS` (`10`, `80.0%` with `fault<=5`), and `RE3-TT` (`52`, `98.1%` with `fault<=5`) saturated at `log_template_jsd >= 0.999` (`RE2-OB` and `RE3-OB` had `0`). Deferred to a `v2` log feature schema update so existing `artifacts/m5_prod_v1/` stays valid.

**ADR-0011 (`quiet -> require p1 > 0.746517` for calibrated multimodal scores):**
- `RE2 -> RE3` zero-shot (`n=90`, `E6_lgbm`): FA **`12.2% -> 4.4%` (`4/90`)**.
- Leave-one-system-out (`n=360`, `E6_lgbm`): FA **`16.4% -> 5.6%` (`20/360`, CI `3.6-8.4%`)**, faults answered **`315/360 (87.5%)`**, Acc@1 when answering **`94.6%`**.
- `M5C OOF` (`360` real faults): **`284/360 (78.9%)`** answered, Acc@1 when answering **`95.1%`**.

## Concurrent In-Process API Load Smoke (`api_load_smoke_v1`)

| Endpoint | Req / Workers | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Codes |
|---|---:|---:|---:|---:|---:|---|
| `GET /api/v1/health` | `100 / 8` | `518.92` | `14.68` | `20.09` | `21.35` | `200: 100` |
| `GET /api/v1/incidents?limit=50` | `80 / 8` | `127.34` | `51.32` | `156.62` | `162.45` | `200: 80` |
| `GET /api/v1/investigations/demo-quickstart_csv` | `80 / 8` | `217.00` | `36.85` | `54.28` | `58.02` | `200: 80` |
| `GET /api/v1/knowledge/search?q=cpu+saturation&top_k=5` | `60 / 6` | `130.57` | `47.56` | `54.49` | `57.16` | `200: 60` |
| `POST /api/v1/investigations/from-telemetry` | `16 / 4` | `16.49` | `238.80` | `278.46` | `296.23` | `201: 16` |

## Limitations / Still `NOT_MEASURED`
- Live Docker Compose, Prometheus/Grafana runtime, container load testing, and live `E12` OpenTelemetry Demo trials remain `NOT_MEASURED` (local Docker Desktop stopped; RAM tight).
- `postgres-migrations` CI job has not yet run on GitHub Actions because `feat/calibrated-evidence-gate` is not yet pushed.
- `M5B-Listwise` neural probabilities were not replayed inside `E12-offline-multimodal`; only `E6_lgbm` and `E6_platt_lr` from `artifacts/m5_prod_v1/` were scored.
- Automatic cross-modality contradiction flagging remains disabled in serving because `strong_signal_threshold=0.5` is unit-unaligned across CUSUM/JSD/trace ratios.
