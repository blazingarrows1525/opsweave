# Dataset Cards (RCAEval Suites Ingested)

| Suite | System | Cases | Modalities | Raw Size | HF Revision | Licence | Status |
|---|---|---:|---|---:|---|---|---|
| `RE1-OB` | Online Boutique | 125 | Metrics | 30.67 MiB | `8b6c06a7` | MIT | Verified & evaluated (11 warning, 0 quarantined; Sock Shop pod leak in `productcatalogservice_cpu_3`) |
| `RE1-SS` | Sock Shop | 125 | Metrics | 14.75 MiB | `8b6c06a7` | MIT | Verified & evaluated (25 warning, 0 quarantined) |
| `RE1-TT` | Train Ticket | 125 | Metrics | 69.77 MiB | `8b6c06a7` | MIT | Verified, evaluation running |
| `RE2-OB` | Online Boutique | 90 | Metrics, Logs, Traces | 879.78 MiB | `8b6c06a7` | MIT | Verified & evaluated (15.05M logs, 34.46M spans, `frontendservice -> frontend` alias) |
| `RE3-OB` | Online Boutique | 30 | Metrics, Logs, Traces | 131.76 MiB | `8b6c06a7` | MIT | Verified & evaluated (2.10M logs, 4.76M spans, OOD code-level faults `f1`–`f5`) |

- **Total verified benchmark corpus on disk:** **`495` real failure cases** (~`1.10 GiB` raw).
- **Deferred:** `RE2-SS` (no traces), `RE2-TT` (large Train Ticket traces, `~1.9 GiB`), `RE3-SS`, `RE3-TT`, LogHub (log-only academic), OpenTelemetry Demo (Docker stopped).