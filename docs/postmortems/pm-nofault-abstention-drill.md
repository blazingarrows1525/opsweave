# Postmortem: False-Alarm Drill on Healthy Telemetry (ADR-0010 / ADR-0011)
- **Document ID:** `PM-NOFAULT-GATE-001`
- **Version:** `1.0.0`
- **Incident ID:** `NOFAULT:calibration_drill`
- **System:** `opsweave`
- **Origin:** `benchmark_rcaeval`
- **Applies to:** `abstention`, `false-alarm`, `calibration`, `healthy-window`, `adr-0010`, `adr-0011`

## Summary
Benchmark-derived drill (not a production outage) measuring what OpsWeave does when given completely healthy pre-injection telemetry. Relative top-minus-second normalization previously forced `SUPPORTED_HYPOTHESIS` verdicts even when no service was anomalous.

## Root Cause
Per-incident max normalization maps noise to `1.0` whenever all candidate services stay near baseline. Before adding an absolute healthy-window exceedance floor, metrics-only replay named a root cause in `300/375` (`80.0%`) healthy windows and unsupervised multimodal replay fired in `217/360` (`60.3%`).

## Detection & Evidence
- `ADR-0010` cut metrics-only false alarms from `80.0%` to `3.7%` (`14/375`) and unsupervised multimodal false alarms from `60.3%` to `3.3%` (`12/360`).
- `ADR-0011` added `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517` (fitted on `RE2` quiet windows, `alpha=0.05`), cutting zero-shot `RE2 -> RE3` calibrated `E6_lgbm` false alarms from `12.2%` (`11/90`) to `4.4%` (`4/90`) and LOSO from `16.4%` to `5.6%`.

## Follow-up Actions
1. Never let human review approval upgrade an abstained verdict without new evidence.
2. Re-run healthy-window placebo replays whenever ranker scoring curves change materially.
