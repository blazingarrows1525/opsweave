# Runbook: Packet Loss & Intermittent Errors (`loss`)
- **Document ID:** `RB-NET-LOSS-001`
- **Version:** `1.0.0`
- **Trust level:** `approved_runbook`
- **Applies to:** `loss`, `checkoutservice`, `currencyservice`, `emailservice`, `productcatalogservice`, `recommendationservice`, `cartservice`, `adservice`

## Symptoms
Intermittent tail latency spikes (`latency-90`), rising gRPC/HTTP error ratios, TCP retransmissions, and retry bursts. Metric-only peak Z-scores frequently surface `checkoutservice` or `frontend` instead of the packet-dropping callee.

## Discriminating Evidence Checks
1. Compare `trace_error_delta` and incoming vs outgoing edge error ratios (`topo_edge_in_err_delta` vs `topo_edge_out_err_delta`).
2. Inspect log template distribution shift (`log_template_jsd`) and unseen log templates (`log_unseen_template_ratio`) even when explicit error keywords are sparse.
3. Verify whether `statusCode` is null (HTTP edge spans in RE2-OB) — never treat null status codes as errors.

## Safe Read-Only Next Checks
- Read interface drop counters (`rx_dropped`, `tx_dropped`), conntrack table utilisation, and CNI/mesh metrics.
- Inspect read-only retry/circuit-breaker logs across callers of the suspect service.
- Check whether packet loss is confined to one pod/node or spans all replicas.
