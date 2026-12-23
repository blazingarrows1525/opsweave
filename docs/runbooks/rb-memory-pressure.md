# Runbook: Microservice Memory Pressure (`mem`)
- **Document ID:** `RB-MEM-001`
- **Version:** `1.0.0`
- **Trust level:** `approved_runbook`
- **Applies to:** `mem`, `adservice`, `cartservice`, `checkoutservice`, `currencyservice`, `emailservice`, `productcatalogservice`, `recommendationservice`, `redis`

## Symptoms
Gradual or step increase in resident memory (`mem`) over the faulty window, sometimes accompanied by elevated GC latency, rising `cpu` from garbage collection, or container OOM restarts.

## Discriminating Evidence Checks
1. Verify sustained `mem` drift via CUSUM and EWMA rather than single-point spikes.
2. Inspect `workload` alongside `mem` to rule out benign traffic-proportional cache growth.
3. Check whether `redis` or downstream cache saturation correlates with caller memory buffers.

## Safe Read-Only Next Checks
- Inspect read-only heap allocation metrics, GC pause percentiles, and `container_oom_events_total`.
- Verify whether memory usage plateaus or increases monotonically over the incident window.
- Compare container memory limits against peak working-set usage in read-only orchestration status.
