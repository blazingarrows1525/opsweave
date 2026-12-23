# Runbook: Microservice CPU Saturation (`cpu`)
- **Document ID:** `RB-CPU-001`
- **Version:** `1.0.0`
- **Trust level:** `approved_runbook`
- **Applies to:** `cpu`, `adservice`, `cartservice`, `checkoutservice`, `currencyservice`, `emailservice`, `productcatalogservice`, `recommendationservice`

## Symptoms
Sustained CPU metric elevation relative to the pre-incident normal window (often captured strongly by CUSUM and EWMA). Latency (`latency-50`, `latency-90`) may rise on the affected service and propagate to upstream callers such as `frontend` or `checkoutservice`. Log keyword counts (`error`, `timeout`) may remain zero during pure CPU contention.

## Discriminating Evidence Checks
1. Compare local **self-execution time** (`trace_self_p95_log_ratio`) against caller total duration to separate the saturated callee from upstream callers.
2. Check whether `cpu` CUSUM peak exceeds downstream callees (`topo_cusum_excess_over_down > 0`).
3. Verify memory (`mem`) and error rate deltas to distinguish pure compute contention from GC thrashing or OOM pressure.

## Safe Read-Only Next Checks
- Inspect container CPU quota throttling ratios and CFS periods in read-only metrics storage.
- Compare recent deployment/change timestamps and pod restart counts for the top-ranked service.
- Check horizontal replica count stability and load-generator request rate (`workload`) during the window.
- Review runtime CPU profile snapshots if continuous profiling is enabled.

## What This Runbook Does NOT Authorize
Do not automatically restart pods, raise CPU limits, or rescale deployments.
