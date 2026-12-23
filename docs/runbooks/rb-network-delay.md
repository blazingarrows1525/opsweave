# Runbook: Network Latency & Delay Propagation (`delay`)
- **Document ID:** `RB-NET-DELAY-001`
- **Version:** `1.0.0`
- **Trust level:** `approved_runbook`
- **Applies to:** `delay`, `checkoutservice`, `currencyservice`, `emailservice`, `productcatalogservice`, `recommendationservice`, `cartservice`, `adservice`

## Symptoms
Metric-only detectors frequently misattribute `delay` faults to **upstream caller hubs** (`frontend`, `checkoutservice`) because latency accumulates along synchronous gRPC/HTTP call chains while the injected callee's local CPU/mem may stay flat.

## Discriminating Evidence Checks
1. Prioritise trace **self-time** (`trace_self_p95_log_ratio`, `trace_self_rz_peak`) over total span duration.
2. Inspect observed call edges (`caller -> callee`): a healthy caller shows high outgoing edge latency (`topo_edge_out_p95_log_ratio`) with flat self-time, while the root callee shows elevated incoming edge latency and self-time.
3. Cross-check downstream callee anomaly excess (`topo_self_rz_excess_over_down`).
4. Treat missing trace coverage (`has_traces == 0`) honestly — abstain or mark `LOW_CONFIDENCE` when a suspect service lacks spans.

## Safe Read-Only Next Checks
- Check read-only network RTT, TCP retransmission counters, and service-mesh Envoy upstream timeout stats.
- Compare latency histograms across availability zones or nodes hosting the top-ranked callee.
- Verify retry amplification ratios between callers and the suspected callee.
