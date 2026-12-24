# ADR-0012: Sparse-Log JSD Window Masking & Advisory Cross-Modality Disagreement

- **Status:** Accepted
- **Date:** 2026-12-24
- **Evidence:**
  - `experiments/evaluation/sparse_jsd_ablation_v1/results.json`
  - `experiments/fusion/m5_prod_oof_v2/results.json`
  - `experiments/evaluation/contradiction_calibration_v1/results.json`

## Context

1. Unmasked Jensen-Shannon divergence (`log_template_jsd`) returns its hard ceiling `1.0` whenever either the normal or faulty window has zero log lines for a service. Across `720` RE2/RE3 windows (`360` healthy placebo + `360` faulty), `21.7%` of healthy incidents saturated at `JSD=1.000` (`RE2-SS`: `35.6%`, `RE3-SS`: `26.7%`, `RE3-TT`: `70.0%`).
2. `workflow.py` previously gated cross-modality disagreement on a single unaligned threshold (`0.5`) across `cusum_max` (often `>10^4`), `log_template_jsd` (`[0, 1]`), and `trace_self_p95_log_ratio`, and only incremented `contradiction_count` if `flag_modality_disagreement=True` was explicitly supplied.

## Decisions

1. **Mask sparse `log_template_jsd` when either window has `< 10` lines (`MIN_JSD_WINDOW_COUNT = 10`).**
   - `analyze_case_logs` defaults to `min_jsd_window_count=10` (`LOG_FEATURE_VERSION = "logs_v1.2.0"`), retaining `min_jsd_window_count=0` for `v1` reproduction.
   - `service.py` applies the same `min_count=10` mask in `unsupervised_multimodal_blend_v2_jsd_min10`.
   - `artifacts/m5_prod_v1/` is **preserved unchanged** for prior release reproducibility. `artifacts/m5_prod_v2/` (`M5C_tri_blend_oof_v2_jsd_min10`) is selected automatically via `OPSWEAVE_MODEL_BUNDLE=auto` (or explicitly pinned to `m5_prod_v1`).
   - Head-to-head leak-free results (`360` faulty + `360` placebo):
     - `M5C_tri_blend` Acc@1: `0.8917 -> 0.8972` (`+0.0055`), `MRR` `0.9361 -> 0.9384`, `RE3` zero-shot `0.7667 -> 0.7889` (`+0.0222`), `RE3-TT` `0.9000 -> 0.9667`, `ECE-10` `-0.000143`, `Acc@1|answered` held at `0.9957`. Tradeoff: `RE2-SS` `-0.0111`, `Acc@3` `-0.0055`, `E6_lgbm` LOSO FA `0.0500 -> 0.0528`.
     - `unsupervised_multimodal_blend` Acc@1: `0.5778 -> 0.5861` (`+0.0083`), `RE2-SS` `0.5667 -> 0.6222` (`+0.0555`), `Acc@3` `+0.0166`; `ADR-0010` healthy false alarms halved (`1.11% -> 0.56%` pooled `360`, `2.22% -> 1.11%` `RE3`). Tradeoff: `acc|ans` `0.6316 -> 0.6159`.
2. **Keep calibrated cross-modality disagreement advisory (non-abstaining).**
   - Fitted strictly on `RE2` quiet placebo windows (`n=245`) at `q99` with `20%` top-vs-second relative margin:
     - `metric_analysis`: `cusum_max > 17572.5`
     - `log_analysis`: `log_template_jsd > 0.4985`
     - `trace_analysis`: `trace_self_p95_log_ratio > 0.6502`
   - Disagreement rate on healthy windows: `0.0%` (`0/270` `RE2`), `1.1%` (`1/90` `RE3`).
   - Disagreement rate on real faults: `8.1%` (`29/360`), with the **ground-truth service among the disagreeing leaders in `21/29` (`72.4%`) cases** (`9/9` `RE2-OB`, `8/9` `RE2-SS`, `4/4` `RE2-TT`).
   - Therefore, forcing `contradiction_count += 1` (`CONFLICTING_EVIDENCE` abstention) is **falsified** — different modalities legitimately peak on different services during real incidents. OpsWeave emits a calibrated advisory warning naming each modality leader and reserves `CONFLICTING_EVIDENCE` for explicit caller-flagged contradictions.

## Consequences

- Zero-weight Docker/PyPI fallback cuts healthy false alarms in half (`0.56%`) and removes `JSD=1.000` artifacts from low-volume services.
- Existing tests and publications pinning `m5_prod_v1` remain reproducible via `OPSWEAVE_MODEL_BUNDLE=m5_prod_v1`.
- SREs receive high-precision (`0.0%` `RE2` / `1.1%` `RE3` placebo) cross-modality disagreement warnings without degrading recall on real outages.
