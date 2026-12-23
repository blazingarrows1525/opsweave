# ADR-0010: Healthy-Window Gate for Abstention
- **Date:** 2026-12-23 | **Status:** Accepted
- **Evidence:** `experiments/evaluation/e12_offline_no_fault_v1/results.json`

## Context
Candidate scores are divided by the incident's own maximum, so the top service scores about `1.0` even when nothing is wrong. On `375` matched fault-free windows from RE1, the gate named a root cause in `300` (`80.0%`).

## Decision
Add an absolute statistic: the largest per-service share of post-alert metric samples whose robust |z| exceeds `3.5`. The threshold `0.412037` is set on fault-free windows for a 5% false-alarm target.

At or below the threshold:
- **Metrics only:** `INSUFFICIENT_EVIDENCE`.
- **Logs or traces present, score not calibrated:** `LOW_CONFIDENCE`.
- **Logs or traces present, score calibrated:** keep the status and add a warning that the conclusion rests on logs and traces. In this group the ranker was still right in `62/71` cases (`87.3%`), so abstaining would discard mostly correct answers.

## Results (metrics only, thresholds fitted on other folds)

| Policy | False alarms, no fault | Faults answered | Acc@1 when answering |
|---|---|---|---|
| Before | `300/375` (`80.0%`) | `184/375` (`49.1%`) | `166/184` (`90.2%`) |
| Deployed | `14/375` (`3.7%`, CI `2.2-6.2%`) | `150/375` (`40.0%`) | `141/150` (`94.0%`) |
| Deployed, threshold from other systems | `14/375` | `151/375` | `142/151` |

## Consequences
- The system answers fewer real faults: `40.0%` instead of `49.1%`.
- The false-alarm rate is measured for metrics only. For incidents with logs or traces it is `NOT_MEASURED`.
- The windows come from three demo applications. Recalibrate on your own healthy telemetry before relying on the threshold elsewhere.

## Alternatives rejected
Maximum CUSUM, maximum robust z, and mean robust z detected fewer faults at the same false-alarm target. Dropping the existing margin rule answered `87.2%` of faults, but Acc@1 when answering fell to `73.7%`.
