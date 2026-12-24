# Dataset Feasibility & Provenance Report

**Date:** 2026-12-23  
**Primary inspection source:** Live Hugging Face API & `cases.parquet` (revision `8b6c06a7a15bcecdbf70b611a13b789c5925dc17`, last modified `2026-11-21T11:21:39Z`)

## 1. RCAEval (Primary Benchmark)

- **Repository:** `https://github.com/phamquiluan/RCAEval` (commit `3c3e25f3f50a511beb777117b63ead4acb8fdf5a`, pushed `2026-11-23`)
- **Hugging Face Dataset:** `https://huggingface.co/datasets/phamquiluan/RCAEval` (revision `8b6c06a7a15bcecdbf70b611a13b789c5925dc17`)
- **Licence:** MIT (both GitHub code and HF dataset metadata; individual baseline algorithm licences in `LICENSES/` vary).
- **Format:** Lossless Parquet (`zstd`) conversions of original JSON/CSV telemetry (`cases.parquet` SHA-256: `EC0008C90D0C97076BC98370AC824C3C5A49BE95D00BD6D6044EA8061861D271`, 31,157 bytes).
- **Total HF repo size:** 2,080 files, **3,282.84 MiB** (reduced from ~38 GB original raw archives).

### Exact Suite Breakdown (Verified from `cases.parquet`, 735 rows, 0 nulls)

| Dataset | System | Cases | Faults | Metrics/Case | Logs | Traces | Extra Files | Duration (min) | Measured Size |
|---|---|---:|---|---:|---:|---:|---|---|---:|
| **RE1-OB** | Online Boutique | 125 | cpu, delay, disk, loss, mem | 49-59 | 0 | 0 | none | 12.0-70.0 | **30.64 MiB** |
| **RE1-SS** | Sock Shop | 125 | cpu, delay, disk, loss, mem | 57-63 | 0 | 0 | none | 10.1-12.0 | (in RE1: 115.10 MiB) |
| **RE1-TT** | Train Ticket | 125 | cpu, delay, disk, loss, mem | 198-238 | 0 | 0 | none | 12.0-16.0 | (in RE1: 115.10 MiB) |
| **RE2-OB** | Online Boutique | 90 | cpu, delay, disk, loss, mem, socket | 69-77 | 90 (110K-181K) | 90 (200K-413K) | none | 15.5-24.0 | **879.75 MiB** |
| **RE2-SS** | Sock Shop | 90 | cpu, delay, disk, loss, mem, socket | 74-82 | 90 | **0** | none | 24.0 | (in RE2: 2,850.84 MiB) |
| **RE2-TT** | Train Ticket | 90 | cpu, delay, disk, loss, mem, socket | 340-376 | **89** | 90 | none | 24.0 | (in RE2: 2,850.84 MiB) |
| **RE3-OB** | Online Boutique | 30 | f1-f5 | 68-101 | 30 | 30 | none | 24.0 | (in RE3: 316.85 MiB) |
| **RE3-SS** | Sock Shop | 30 | f1-f4 | 80-107 | 30 | **0** | 8 `root_cause.txt` | 24.0 | (in RE3: 316.85 MiB) |
| **RE3-TT** | Train Ticket | 30 | f1-f4 | 294-322 | 30 | 30 | none | 30.0 | (in RE3: 316.85 MiB) |

### Key Verified Schema Findings (Sample: `re1ob_adservice_cpu_1/metrics.parquet`)

- `time`: `int64` Unix **seconds**, 1-second step across 4,201 rows (`70.0 min`), 0 duplicates, 0 nulls in sampled case.
- `inject_time.txt`: ASCII Unix seconds (`1685202688`), splits `normal` (`time < inject_time`) and `faulty` (`time >= inject_time`).
- Column naming: `{entity}_{metric_type}` where suffixes observed include `cpu`, `mem`, `load`, `latency`, `error`.
- **Entity heterogeneity:** Observed prefixes include non-target/infra/proxy entities (`PassthroughCluster`, `frontend-external`, `main`, `redis`) alongside microservices. Not every entity has every metric.
- **No topology file** in RE1-OB. Dependency edges require RE2/RE3 traces or OTel Demo traces.
- **RE1-OB duration variance:** `n_timesteps` ranges from 721 (12 min: 360 normal + 361 faulty) to 4,201 (70 min: 2,100 normal + 2,101 faulty).
- **Known upstream gaps:** `re2tt_ts-auth-service_cpu_1` lacks logs; Sock Shop (`RE2-SS`, `RE3-SS`) lacks traces; RE1 is metric-only; RE3 has opaque fault codes `f1`-`f5`; root-cause service pools differ between RE1-OB and RE2-OB.

### Verified Full RE1-OB Ingestion Findings (125 Cases, 2026-12-23)

- **Quality status:** `114 valid`, `11 warning` (all `missing_values` only), `0 quarantined`, `0` duplicates, `0` non-finite values, `0` invalid timestamps, `0` unparseable columns.
- **Volume:** `262,603` wide rows -> `13,385,542` canonical long points; raw `30.67 MiB`, processed `83.11 MiB` (Zstd Parquet).
- **Unique `metric_name` values observed (8):** `cpu`, `error`, `latency`, `latency-50`, `latency-90`, `load`, `mem`, `workload`.
- **Upstream data-integrity anomaly #1 (`re1ob_productcatalogservice_cpu_3`):** `99,312` missing values (`40.76%`). All 24 `*_load` and `*_error` columns are missing for `4,138/4,201` rows (only first 63 s populated). That same 63 s window (`1685371155..1685371217`) also contains stale **Sock Shop** entity series (`carts`, `catalogue`, `front-end`, `orders`, `InboundPassthroughClusterIpv4`) from a prior deployment scrape.
- **Upstream data-integrity anomaly #2 (`re1ob_cartservice_disk_3`):** Contains ephemeral `frontend-check_mem` (`300/721` non-null rows, `1702362774..1702363073`).
- **Remaining 9 warning cases:** Missingness ranges from `0.06%` (`re1ob_adservice_cpu_5`, 119 cells) to `2.28%` (`re1ob_checkoutservice_cpu_4`, 2,987 cells). No case is silently dropped; valid-only vs warning-only diagnostics are reported separately.

### Subset Selection for Milestone 1

- **Selected:** **RE1-OB** (`125 cases`, `30.64 MiB`, MIT).
- **Next expansions (deferred):** `RE1-SS` + `RE1-TT` (~84.46 MiB) for cross-system metrics holdout (E10); `RE2-OB` (879.75 MiB) for multimodal logs + traces + topology graph; `RE3-OB` for code-level faults.


### Real-Data Quality Anomaly Discovered During Ingestion
- `re1ob_productcatalogservice_cpu_3` contains **99,312 of 104,555 missing values (40.76% missing)** across the entire RE1-OB suite and includes co-scheduled Sock Shop entity prefixes (`carts`, `catalogue`, `front-end`, `orders`, `InboundPassthroughClusterIpv4`). `re1ob_cartservice_disk_3` also contains `frontend-check`. Preserved intact and flagged as `warning` (zero silent drops/imputation).

## 2. OpenTelemetry Demo (Secondary Live Validation Environment)

- **Repository:** `https://github.com/open-telemetry/opentelemetry-demo` (release `3.2.0`, `2026-12-10`, Apache-2.0).
- **RAM requirement:** ~3 GiB (minimal) / ~6 GiB (full). **Deferred** while Docker daemon is stopped and free RAM is 2.67 GiB.
- **Verified `demo.flagd.json` flags (22 flags on `main`):**
  `adFailure`, `adHighCpu`, `adManualGc`, `aiRunawayAgent`, `aiSlowResponse`, `cartFailure`, `cartMetricCardinalityOverflow`, `emailMemoryLeak`, `emitRawPii`, `failedReadinessProbe`, `imageSlowLoad`, `intlShippingSlowdown`, `kafkaConsumerDead`, `kafkaQueueProblems`, `loadGeneratorFloodHomepage`, `paymentFailure`, `paymentUnreachable`, `productCatalogFailure`, `productCatalogLockContention`, `recommendationCacheFailure`, `valkeyMemoryPressure`, `webInteractionSlowdown`.

## 3. LogHub (Supplementary Log-Only Corpus)

- **Repository:** `https://github.com/logpai/loghub` (pushed `2026-12-21`).
- **Licence:** Custom academic/research licence (`NOASSERTION` on GitHub): free for research/academic work with repo URL reference and ISSRE 2023 citation (Zhu et al., 2023); sub-datasets may carry distinct upstream terms.
- **Status:** Deferred (`NOT_DOWNLOADED`). Not microservice multimodal root-cause ground truth.

## 4. OpenRCA 2.0 (External Test)

- **Source:** `https://huggingface.co/datasets/anon-ops/ops-lite` at `581eba39d0bfd2d397eded6cd7cbe3303255521a`, Apache-2.0, `6,372` files, `2,872,907,615` bytes, all matching their published hashes. The publisher's account is anonymous.
- **Content:** `455` fault injections on Train Ticket, Hotel Reservation and the OpenTelemetry Demo with metrics, logs and traces. `437` have one root service.
- **Use:** external test of the ranker, see `docs/experiment_reports/milestone_21_openrca2_external_test.md`.
- **Considered and not used:** NURSE (CC BY-NC 4.0), AnoMod (CC BY 4.0).
- **Second external test — Nezha (FSE 2023):** `https://github.com/IntelligentDDS/Nezha` at `d8140101fdb4e7dfb60d3ef9f64706f382b68470`, MIT, `1,172` files (`3,038,162,628` bytes), Git blob SHA-1 verified (`data/manifests/nezha_manifest.json`). `101` faults (`56` OB, `45` TT); see `docs/experiment_reports/milestone_24_nezha_external_test.md`.
