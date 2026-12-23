# Runbook: Socket & File-Descriptor Exhaustion (`socket`)
- **Document ID:** `RB-SOCKET-001`
- **Version:** `1.0.0`
- **Trust level:** `approved_runbook`
- **Applies to:** `socket`, `checkoutservice`, `currencyservice`, `emailservice`, `productcatalogservice`, `recommendationservice`

## Symptoms
Rising `socket` metric counts (available in RE2-OB), connection timeouts, elevated `latency-90`, and sudden error deltas when ephemeral ports or file descriptors saturate.

## Discriminating Evidence Checks
1. Compare `socket` metric drift alongside `workload` to distinguish connection leaks from traffic spikes.
2. Inspect trace error propagation and incoming edge duration ratios on services calling external or downstream endpoints.
3. Look for novel log templates (`log_unseen_template_ratio`) referencing refused connections or deadline exceeded.

## Safe Read-Only Next Checks
- Read `/proc/net/sockstat`-derived exporter counts (TIME_WAIT, ESTABLISHED) and open FD ratio metrics.
- Check keep-alive pool configuration and idle connection timeouts in read-only service manifests.
