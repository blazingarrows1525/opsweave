# ADR-0011: Quiet-Metric Confidence Floor for Calibrated Multimodal Rankers
- **Date:** 2026-12-23 | **Status:** Accepted
- **Evidence:** `experiments/evaluation/e12_offline_multimodal_no_fault_v1/results.json`, `experiments/evaluation/e12_offline_multimodal_no_fault_v1/calibration_summary.json`

## Context
[ADR-0010](ADR-0010-healthy-window-gate.md) bypassed the healthy-window abstention check whenever logs or traces were present AND `score_is_calibrated=True`. Replaying all `360` real fault-free pre-injection multimodal windows from `RE2-{OB,SS,TT}` and `RE3-{OB,SS,TT}` (`25,932,717` Drain3 log lines, `57,343,106` trace spans) showed:
- Unsupervised multimodal blend false alarms fell from **`60.3%` (`217/360`)** to **`3.3%` (`12/360`, CI `1.9-5.7%`)** under ADR-0010.
- Calibrated rankers still fired false alarms under the bypass: `E6_lgbm` **`16.4%` (`59/360`, CI `12.9-20.6%`)** and `E6_platt_lr` **`10.3%` (`37/360`, CI `7.6-13.9%`; `17.8%` on held-out `RE3`)**.
- `141` placebo candidate rows across `RE2-SS/TT` and `RE3-SS/TT` saturated at `log_template_jsd >= 0.999` due to sparse-count (`0 -> 1` or `<= 5`) log bursts (`RE2-OB` and `RE3-OB` had `0` saturated rows).

## Decision
Add `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517`, fitted strictly as the finite-sample conformal quantile (`alpha = 0.05`) on quiet `RE2` fault-free multimodal windows (`n = 245`, `E6_lgbm`). When `incident_exceedance <= HEALTHY_EXCEEDANCE_THRESHOLD` and `score_is_calibrated=True` on multimodal incidents:
- `top_score <= 0.746517` -> downgrade to `LOW_CONFIDENCE` (`quiet_metrics_calibrated_score_below_threshold`).
- `top_score > 0.746517` -> keep `SUPPORTED_HYPOTHESIS` with the existing `conclusion_rests_on_logs_and_traces` warning.

## Results (E6_lgbm, `alpha = 0.05`)
| Validation Split | Threshold | False Alarms (Before -> After) | Real Faults Answered | Acc@1 when Answering |
|---|---|---|---|---|
| Zero-shot `RE2 -> RE3` (`n=90`) | `0.7465` | `12.2% (11/90) -> 4.4% (4/90)` | `56/90 (62.2%)` | `69.6%` |
| Leave-one-system-out (`n=360`) | `OB 0.7468 / SS 0.8005 / TT 0.6664` | `16.4% (59/360) -> 5.6% (20/360, CI 3.6-8.4%)` | `315/360 (87.5%)` | `94.6%` |
| Pooled (`n_q=323`) | `0.7465` | `16.4% (59/360) -> 5.6% (20/360)` | `315/360 (87.5%)` | `94.6%` |
| `M5C OOF` real faults (`n=360`) | `0.7465` | — | `284/360 (78.9%)` | `95.1%` |

## Caveats & Deferred Work
- `0.746517` is calibrated for sharp GBDT probabilities (`E6_lgbm`). `E6_platt_lr` produces flatter probabilities (`RE2` quiet `alpha=0.05` threshold `0.3995`), so teams serving different rankers must recalibrate on their own healthy windows.
- Sparse-count `log_template_jsd` saturation (`0 -> 1` log lines yielding `1.0`) is documented for a `v2` log feature schema update; modifying it now would invalidate the trained `artifacts/m5_prod_v1/` model bundle.
