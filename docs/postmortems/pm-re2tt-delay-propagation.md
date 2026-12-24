# Postmortem: Distributed Delay Propagation & Self-Time Attribution (RE2-TT)
- **Document ID:** `PM-RE2TT-DELAY-001`
- **Version:** `1.0.0`
- **Incident ID:** `RE2-TT:delay_study`
- **System:** `tt`
- **Origin:** `benchmark_rcaeval`
- **Applies to:** `delay`, `traces`, `ts-route-service`, `ts-travel-service`, `tt`, `re2-tt`

## Summary
Benchmark-derived analysis (not a production outage) of delay injection across the 68-service Train-Ticket (`RE2-TT`) microservice topology. Upstream callers exhibited inflated total span durations whenever a downstream callee stalled, masking the true fault origin under naive span duration ranking.

## Root Cause
Wait-time propagation inflated parent span totals (`duration`), causing caller services to appear slower than the stalled callee. Subtracting child span intervals to isolate **self-execution time** (`trace_self_p95_log_ratio`) cleanly localized the bottleneck.

## Detection & Evidence
- Topology-safe gated ensemble (`M5A_topo_safe_gated`) achieved `Acc@1=0.9889` (`89/90`), `Acc@3=1.0000`, and `MRR=0.9944` on `RE2-TT`.
- Dropping traces (`E11`) degraded LightGBM `E6_lgbm` sharply to `0.2667` while listwise neural fusion (`M5B_listwise`) held `0.7556`.

## Follow-up Actions
1. Always inspect `trace_self_p95_log_ratio` alongside `edge_semantics="observed_call"` (note `is_causal=False`).
2. Keep trace ingestion healthy; monitor missing-modality warnings when spans drop.
