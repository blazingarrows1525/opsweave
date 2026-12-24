# Postmortem: Sparse-Log JSD Saturation on Healthy Windows (RE2-SS / RE3-TT)
- **Document ID:** `PM-RE2SS-JSD-001`
- **Version:** `1.0.0`
- **Incident ID:** `RE2-SS:sparse_jsd_study`
- **System:** `ss`
- **Origin:** `benchmark_rcaeval`
- **Applies to:** `logs`, `jsd`, `sparse`, `socket`, `ss`, `tt`, `re2-ss`, `re3-ss`, `re3-tt`

## Summary
Benchmark-derived study (not a production outage) explaining why Jensen-Shannon divergence (`log_template_jsd`) spiked to `1.000` on healthy low-volume services during placebo replays (`720` windows across RE2 and RE3).

## Root Cause
When a service emits very few lines in either the normal or post-split window (`log_norm_count == 0` or `log_fault_count == 0`), unmasked JSD returns its hard ceiling `1.0`. Without a minimum window count floor, `21.7%` of pooled healthy incidents saturated at `JSD=1.000` (`RE2-SS`: `35.6%`, `RE3-SS`: `26.7%`, `RE3-TT`: `70.0%`).

## Detection & Evidence
- Reference: `experiments/evaluation/sparse_jsd_ablation_v1/results.json`.
- Applying `min_count_per_window=10` cut pooled healthy saturation from `21.7%` to `0.0%` and `placebo_p95` from `1.0000` to `0.2325`.
- Healthy-vs-faulty AUROC jumped: pooled `0.6123 -> 0.6730`, `RE2-SS` `0.6749 -> 0.7873`, `RE2-TT` `0.6304 -> 0.7416`, `RE3-SS` `0.6494 -> 0.9167`, `RE3-TT` `0.5922 -> 0.9167`.

## Follow-up Actions
1. Require minimum normal and faulty log counts before trusting raw `log_template_jsd` anomalies.
2. Benchmark any feature masking change as a versioned challenger bundle before replacing serving models.
