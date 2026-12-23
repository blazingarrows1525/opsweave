# Runbook: Disk I/O Contention (`disk`)
- **Document ID:** `RB-DISK-001`
- **Version:** `1.0.0`
- **Trust level:** `approved_runbook`
- **Applies to:** `disk`, `diskio`, `cartservice`, `checkoutservice`, `currencyservice`, `emailservice`, `productcatalogservice`, `recommendationservice`, `redis`

## Symptoms
Elevated `diskio` metrics (in RE2-OB) or storage-backed latency spikes (`latency-50`, `latency-90`) with secondary `cpu` iowait pressure.

## Discriminating Evidence Checks
1. Check `diskio` and `latency-90` drift relative to normal window (`t < inject_time`).
2. Confirm whether the service uses persistent storage, high-volume logging, or co-located node disk.
3. Check for correlated missing scrape points (`quality_flag == "missing"`) caused by blocked telemetry writers.

## Safe Read-Only Next Checks
- Inspect node disk queue depth, read/write IOPS, and filesystem free-space alerts in read-only monitoring.
- Check container stdout/stderr log volume bursts and flush rates.
