# Dataset Cards — All 9 RCAEval Suites (`735` Real Failure Cases)

Pinned repository: `phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17` (MIT licence; cite Pham et al., WWW 2025).

| Suite | System | Cases | Modalities Present | Raw Size (MiB) | Logs / Spans Extracted | Status |
|---|---|---:|---|---:|---|---|
| `RE1-OB` | Online Boutique | 125 | Metrics | 30.64 | Metrics only (`13.45` pool) | Verified & evaluated (`11` warning, `0` quarantined) |
| `RE1-SS` | Sock Shop | 125 | Metrics | 14.72 | Metrics only (`15.01` pool) | Verified & evaluated (`25` warning, `0` quarantined) |
| `RE1-TT` | Train Ticket | 125 | Metrics | 69.74 | Metrics only (`64.00` pool) | Verified & evaluated (`120` warning, `0` quarantined) |
| `RE2-OB` | Online Boutique | 90 | Metrics, Logs, Traces | 879.75 | `15,053,223` logs / `34,461,235` spans | Verified & evaluated (`810` edges, `0` inj hits) |
| `RE2-SS` | Sock Shop | 90 | Metrics, Logs (`0` traces) | 96.40 | `7,566,220` logs / `0` spans | Verified & evaluated (`0` edges, `0` inj hits) |
| `RE2-TT` | Train Ticket | 90 | Metrics, Logs (`89/90`), Traces | 1,874.68 | `21,012,021` logs / `67,345,051` spans | Verified & evaluated (`4,531` edges, `0` inj hits, `89/90` logs) |
| `RE3-OB` | Online Boutique | 30 | Metrics, Logs, Traces | 131.73 | `2,095,206` logs / `4,755,090` spans | Verified & evaluated (`270` edges, `0` inj hits) |
| `RE3-SS` | Sock Shop | 30 | Metrics, Logs (`0` traces) | 31.21 | `2,298,238` logs / `0` spans | Verified & evaluated (`0` edges, `0` inj hits) |
| `RE3-TT` | Train Ticket | 30 | Metrics, Logs, Traces | 153.91 | `1,627,863` logs / `4,152,676` spans | Verified & evaluated (`1,543` edges, `0` inj hits) |

- **Total verified raw benchmark corpus on disk:** **`735 / 735` real failure cases** across `3` microservice architectures, `6` infrastructure fault classes + `5` code-level fault classes (`f1`–`f5`).
- **Verified data anomalies discovered during ingestion:**
  - `RE1-OB` `re1ob_productcatalogservice_cpu_3`: `99,312 / 104,555` missing values (`40.76%`) + leaked Sock Shop prefixes.
  - `RE2-OB` `traces.parquet`: `frontendservice -> frontend` alias; `null` `statusCode` = unset HTTP edge span (not error).
  - `RE2-SS` `logs.parquet`: contains `NaN`/null log messages (handled via `fillna("")` before `astype(str)` under `pandas 3`).
  - `RE2-TT` `re2tt_ts-auth-service_cpu_1`: `logs.parquet` absent (`89/90` cases have logs).
  - `RE2-SS` & `RE3-SS`: zero traces in raw dataset (`traces.parquet` absent in all cases).
- **Deferred / External:** LogHub (custom academic licence, log-only), OpenTelemetry Demo (Docker daemon stopped).
