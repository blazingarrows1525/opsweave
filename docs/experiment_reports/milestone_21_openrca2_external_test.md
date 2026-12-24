# Milestone 21: External test on OpenRCA 2.0, and training for code faults

## Protocol

Written and committed before any OpenRCA 2.0 case was scored. Only the case list, the labels' counts and the file format of three cases had been read.

### Data

- OpenRCA 2.0, `anon-ops/ops-lite` at `581eba39d0bfd2d397eded6cd7cbe3303255521a`, Apache-2.0, `455` cases. The publisher's account is anonymous. Every file is checked against its published hash.
- Scored: all cases with exactly one required root service. The case list gives `437` (`ts` 269, `hs` 136, `otel-demo` 32). Cases with several required roots are left out because the ranker names one service.
- Systems: Hotel Reservation (`hs`) and the OpenTelemetry Demo (`otel-demo`) are new to the model. Train Ticket (`ts`) is an application it was trained on, in another installation with other instrumentation.
- Code faults: `JVMLatency`, `JVMException` and `JVMReturn` (`39` cases).
- Each case has 5 minutes before and 5 minutes during the fault. RCAEval has 12 to 15 minutes.

### Conversion

- Candidates are all services with container metrics or spans, except load generators, the telemetry collector and the namespace itself. The label is never used to choose them. A root that is missing from the candidates counts as a wrong answer.
- `cpu` and `mem` come from container metrics, held for up to 30 s between samples on a 1 s grid. `workload`, `error`, `latency-50` and `latency-90` come from server spans in 10 s bins that start at the injection time. `socket` and `diskio` have no equivalent and are left out.
- Log lines start with their level, as raw container logs do.

### Part 1: what exists today, unchanged

1. **Trained ranker** (`M5E_knn_gated_oof_v3_jsd_min10`): trained on RE2 only, with its stored policy.
2. **Upload formula** (`generic_unsupervised_multimodal_v1`): what the product applies to telemetry a user uploads.

Healthy test: the same cases with only the 5 minutes before the fault, split in half.

### Part 2: challenger

- **C1:** the same recipe and settings, trained on RE2 plus OpenRCA 2.0. No tuning on the results.
- OpenRCA 2.0 is scored with 5-fold cross-validation grouped by system and root service, so no service is the root in both training and test. RE2 is scored with its existing event-grouped folds, with OpenRCA 2.0 added to training. RE3 is never trained on.

### Promotion

C1 replaces the current ranker only if all three hold:

1. **Code faults** (RE3 `90` + OpenRCA 2.0 `39`): Acc@1 is higher, and the 95% interval of the paired bootstrap difference excludes 0.
2. **Old test:** RE2 Acc@1 falls by at most `0.01`.
3. **False alarms:** with the threshold set by the existing rule (95% of quiet RE2 windows), the rate on healthy RE2, RE3 and OpenRCA 2.0 windows is not higher than the current ranker's.

Anything tried after these results is exploratory and is reported as such.
