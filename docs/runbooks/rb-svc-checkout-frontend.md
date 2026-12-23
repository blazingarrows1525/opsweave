# Service Architecture Note: `frontend` & `checkoutservice` Hubs
- **Document ID:** `RB-ARCH-OB-001`
- **Version:** `1.0.0`
- **Trust level:** `approved_runbook`
- **Applies to:** `frontend`, `frontendservice`, `checkoutservice`, `ob`

## Observed Online Boutique Call Structure (RE2-OB Trace Audit)
- `frontend` (logged as `frontendservice` in RE2-OB `traces.parquet`) fans out to `productcatalogservice`, `currencyservice`, `recommendationservice`, and `checkoutservice`.
- `checkoutservice` orchestrates `currencyservice`, `productcatalogservice`, `emailservice`, and `paymentservice`.
- `recommendationservice` calls `productcatalogservice`.

## Triage Guidance
Because `frontend` and `checkoutservice` aggregate synchronous downstream calls, they are the **most frequent false-positive top-1 hubs** under metric-only ranking (`RE1-OB` `M1c_cusum` failure analysis: `checkoutservice` 16/36 misses, `frontend` 7/36 misses). Always inspect trace self-time and downstream callee anomalies before attributing an incident to either hub.
