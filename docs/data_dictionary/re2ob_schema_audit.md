# RE2-OB Verified Multimodal Schema Audit

**Date:** 2026-12-23  
**Sample inspected:** `re2ob_checkoutservice_cpu_1` (HF revision `8b6c06a7a15bcecdbf70b611a13b789c5925dc17`)  
**Total sample size:** `10.15 MiB` (`metrics`: 157 KiB, `logs`: 337 KiB, `traces`: 10.15 MiB)  
**Inject timestamp:** `1705354566` (Unix **seconds**; 12 min normal + 12 min faulty = 24 min total)

## 1. `metrics.parquet` (`1,441 x 73`)
- `time`: `int64` Unix **seconds**.
- 12 observed entities: `adservice`, `cartservice`, `checkoutservice`, `currencyservice`, `emailservice`, `frontend`, `frontend-external`, `paymentservice`, `productcatalogservice`, `recommendationservice`, `redis`, `shippingservice`.
- 8 metric types: `cpu`, `diskio`, `error`, `latency-50`, `latency-90`, `mem`, `socket`, `workload` (`diskio` and `socket` added relative to RE1-OB).

## 2. `logs.parquet` (`171,322 x 3`, 0 nulls)
- Columns: `timestamp` (`Int64`, Unix **seconds**), `container_name` (`string`), `message` (`string`).
- Split: `85,667` normal / `85,655` faulty lines.
- **No `severity`, no `trace_id`, no `span_id` columns.**
- 10 containers observed (`productcatalogservice` and `frontend-external` absent from logs in this case!).
- Message cardinality varies wildly: `currencyservice` has 2 unique messages across 54,754 lines; `recommendationservice` has 8,835 unique messages across 12,929 lines (ID lists); `cartservice` has 1,522 unique messages across 17,778 lines (UUID `userId`, `productId`).
- Keyword note: `0` lines matched `error|fail|exception|timeout|warn` in this `cpu` fault case — log detectors must model frequency/burst/novelty/template shifts, not keywords alone.

## 3. `traces.parquet` (`391,997 x 11`, `23,969` unique traces)
- Columns: `time` (`string` HH:MM), `traceID`, `spanID`, `serviceName`, `methodName` (18,374 nulls), `operationName`, `parentSpanID` (23,968 nulls — root spans), `startTimeMillis` (`Int64`, 13-digit ms), `startTime` (`Int64`, 16-digit **µs**), `duration` (`Int64`, **µs** — verified directly from parent/child span timing), `statusCode` (`Int64`, 18,374 nulls).
- Split: `196,572` normal / `195,425` faulty spans.
- Null `statusCode` occurs strictly on `operationName == 'frontend'` (HTTP edge spans) — do NOT treat null `statusCode` as error.
- Only **7 services** emit traces: `checkoutservice`, `currencyservice`, `emailservice`, `frontendservice`, `paymentservice`, `productcatalogservice`, `recommendationservice`. Missing: `adservice`, `cartservice`, `shippingservice`, `redis`.
- Minor timestamp rounding observed (`currencyservice` `startTime` ending in `999`/`000 µs`).

## 4. Critical Cross-Modality Schema Findings
1. **Service-name alias mismatch:** `traces.parquet` names the frontend **`frontendservice`**, whereas `metrics.parquet` and `logs.parquet` name it **`frontend`**. Canonical ingestion MUST normalise `frontendservice -> frontend` (`ob:frontend`) while preserving `original_service_name`!
2. **Per-(incident, service) modality masking:** Because different services emit different subsets of `{metrics, logs, traces}`, fusion models MUST carry explicit per-service availability flags rather than treating missing logs/traces as zero anomaly.
3. **Observed directed call graph (excluding self-edges):**
   - `frontend -> productcatalogservice` (84,412 spans)
   - `frontend -> currencyservice` (52,421)
   - `frontend -> recommendationservice` (12,929)
   - `frontend -> checkoutservice` (669)
   - `recommendationservice -> productcatalogservice` (12,929)
   - `checkoutservice -> currencyservice` (2,323)
   - `checkoutservice -> productcatalogservice` (1,655)
   - `checkoutservice -> emailservice` (669)
   - `checkoutservice -> paymentservice` (669)
