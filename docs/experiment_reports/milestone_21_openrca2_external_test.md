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

## Results

Files: `experiments/evaluation/openrca2_external_v1/part1_existing.json`, `part2_challenger_c1.json` and `part3_unseen_system_exploratory.json`. The scoring code first reproduced the stored RE3 result (`0.8222`, largest probability gap `0.0`).

### Part 1: what exists today

| Acc@1 | n | Trained ranker | Upload formula | Chance |
|---|---:|---:|---:|---:|
| All | 437 | `0.4966` [0.4499, 0.5433] | `0.3593` [0.3157, 0.4053] | `0.0324` |
| Code faults | 39 | `0.6154` | `0.5128` | `0.0213` |
| Train Ticket | 269 | `0.5613` | `0.4312` | |
| Hotel Reservation | 136 | `0.3750` | `0.2353` | |
| OpenTelemetry Demo | 32 | `0.4688` | `0.2812` | |
| `PodFailure` only | 102 | `0.0294` | `0.0098` | |

- The ranker does not keep its RCAEval level (`0.9056`) on this dataset.
- It beats the upload formula by `0.1373` [0.0915, 0.1831], but the product does not use it for uploads. It only covers the stored benchmark incidents.
- **False alarms.** At its stored threshold the ranker names a culprit in `42/437` healthy windows (`0.0961`). The upload formula does so in `345/437` (`0.7895`). The real workflow, run on 44 of these windows, agreed with the script in all 44 (39 false alarms), and gave 32 of 44 when the metrics had one sample per 10 s. These windows have a baseline of only 2.5 minutes. Longer uploads are `NOT_MEASURED`.

### Part 2: challenger C1

| Acc@1 | n | Current | C1 | Change [95%] |
|---|---:|---:|---:|---|
| OpenRCA 2.0, service held out | 437 | `0.4966` | `0.7918` | `+0.2952` [0.2517, 0.3410] |
| Code faults, RE3 + OpenRCA 2.0 | 129 | `0.7597` | `0.8140` | `+0.0543` [-0.0310, 0.1395] |
| RE3 (never trained on) | 90 | `0.8222` | `0.7667` | `-0.0556` [-0.1447, 0.0333] |
| RE2 | 270 | `0.9333` | `0.9111` | `-0.0222` [-0.0519, 0.0074] |

| Healthy windows with a culprit named | Current | C1 |
|---|---:|---:|
| RE2 | `4/270` | `3/270` |
| RE3 | `5/90` | `13/90` |
| OpenRCA 2.0 | `42/437` | `46/437` |

**C1 is not promoted.** It fails all three rules: the code-fault interval includes 0, RE2 falls by more than `0.01`, and false alarms rise on RE3 and OpenRCA 2.0. `artifacts/m5_prod_v3/` stays in use, unchanged.

### Part 3: a system never seen in training (exploratory)

Designed after parts 1 and 2 were read. In part 2 the held-out services belong to systems that C1 had seen. Here a whole OpenRCA 2.0 system is left out. Train Ticket is still partly known through RE2-TT.

| Acc@1, all 437 | |
|---|---:|
| Current ranker | `0.4966` |
| C1, system left out | `0.4577` [0.4115, 0.5045] |
| C1's tree model alone, system left out | `0.4645` [0.4183, 0.5114] |
| Upload formula | `0.3593` |

So C1's gain in part 2 comes from knowing the system. More data with the same inputs did not make the ranker better on unknown systems.

### Why dead services are missed (exploratory)

In `98%` of the `PodFailure` cases the root lost most of its spans or log lines. Picking the service that lost the largest share finds the root in `80%` of them (Hotel Reservation `90%`, OpenTelemetry Demo `46%`, Train Ticket `29%`), against `3%` for the ranker. The current inputs treat missing metrics as zero change. The signal needs care: `36%` of healthy windows also contain a service that lost that much, and it does not help with `ContainerKill` or `PodKill`, where the service comes back.

## Next

1. Add inputs for a service that goes silent, judged with a whole system left out.
2. Only then use a trained ranker for uploads, and lower the false alarms there.

## Limits

- The publisher of the dataset is anonymous. The labels were generated by the publisher's own pipeline and were not checked here.
- `socket` and `diskio` are missing from the conversion, and windows are 5 minutes long, so part of the drop may come from the format and not from the systems.
- Only 39 code faults. Three cases accept a second service as the answer; they are scored strictly.

## Commands

```bash
uv run --no-sync python scripts/download_openrca2.py
uv run --no-sync python scripts/extract_openrca2_features.py
uv run --no-sync python scripts/evaluate_openrca2_external.py --part 1   # then 2 and 3
```
