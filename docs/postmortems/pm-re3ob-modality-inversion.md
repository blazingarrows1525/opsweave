# Postmortem: Code-Fault Modality Inversion in Online Boutique (RE3-OB)
- **Document ID:** `PM-RE3OB-CODE-001`
- **Version:** `1.0.0`
- **Incident ID:** `RE3-OB:modality_inversion`
- **System:** `ob`
- **Origin:** `benchmark_rcaeval`
- **Applies to:** `ob`, `re3-ob`, `code-fault`, `logs`, `modality-inversion`, `cartservice`, `checkoutservice`

## Summary
Benchmark-derived analysis (not a production outage) documenting severe distribution shift between infrastructure faults (`RE2-OB`) and code-level faults (`RE3-OB`). Relying solely on resource metrics misses application-layer regressions that surface first in log templates.

## Root Cause
Infrastructure benchmarks (`RE2-OB`) rarely produce novel error templates, causing log-only classifiers (`E2_logs_only`) to underperform (`Acc@1=0.2556`). On `RE3-OB` code faults, application exceptions immediately shifted template distributions, inverting modality importance (`E2_logs_only` jumped to `0.8667` zero-shot).

## Detection & Evidence
- Sparse-log JSD healthy-vs-faulty AUROC on `RE3-OB` remained `1.0000` across all count thresholds (`0`, `5`, `10`, `20`).
- Zero-shot cross-modal `CrossModalGAT` (`re2ob -> re3ob`) reached `0.9333` by keeping log channels active.

## Follow-up Actions
1. Never disable log anomaly channels simply because metrics dominate historical infra benchmarks.
2. Surface explicit warnings whenever metric leaders and log leaders point to different services.
