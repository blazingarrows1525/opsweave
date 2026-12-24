# Milestone 22: Baseline-relative silence features for dead services

## Protocol

Written and committed **before** any silence feature was computed or scored. Only the dataset-wide median fault-to-baseline count ratios and zero-fault shares (without labels or fault types) were inspected to confirm window-duration behaviour (notably `re2ob_checkoutservice_cpu_2` has a 39 s trace post-window vs 720 s baseline, and OpenRCA 2.0 has exact 300 s / 300 s windows with cluster-wide median fault/baseline ratios of `0.252` for logs and `0.313` for traces).

### Hypothesis

In Milestone 21, `98%` of OpenRCA 2.0 `PodFailure` cases caused the root service to lose most of its spans or log lines, yet `M5E_knn_gated_oof_v3_jsd_min10` scored `0.0294` on `PodFailure`. Current trace features contain no drop feature at all, and `log_vol_log_ratio` neither normalises against cluster-wide traffic drops nor accounts for baseline count size.

### Exact Feature Definition (no tuning, shared helper `opsweave.common.silence`)

For each modality `m` in `{"log", "trace"}` with baseline count `n_i` and fault count `f_i` per candidate service `i`, using `MIN_SILENCE_NORM_COUNT = 10` (matching `MIN_JSD_WINDOW_COUNT = 10`):

- Let `active = [j for j in incident if n_j >= 10]`. If `len(active) < 2`, all three features are `0.0`.
- Let `r_med = median(f_j / n_j for j in active)` and `med_log_drop = median(log((n_j + 1) / (f_j + 1)) for j in active)`.
  - Both peer medians cancel unequal window durations (`T_fault / T_norm`) and cluster-wide traffic collapses algebraically.
- For each service `i` (if `n_i < 10` or `r_med <= 0.0`, all three features are `0.0`):
  1. `<m>_peer_drop_frac = clip(1.0 - (f_i / n_i) / r_med, 0.0, 1.0)`
  2. `<m>_excess_drop_log = clip(log((n_i + 1) / (f_i + 1)) - med_log_drop, 0.0, 10.0)`
  3. `<m>_drop_z = clip((E_i - f_i) / sqrt(max(E_i, 1.0)), 0.0, 100.0)` where `E_i = n_i * r_med`

Total: **6 new features** (`log_peer_drop_frac`, `log_excess_drop_log`, `log_drop_z`, `trace_peer_drop_frac`, `trace_excess_drop_log`, `trace_drop_z`), routed automatically into the `logs` and `traces` modality groups. `SchemaKnnShiftGate` remains unchanged (pre-injection schema columns only).

### Evaluation Design

Identical model recipe, hyperparameters, seed (`42`), and splits as Milestone 21 (`evaluate_openrca2_external.py`):

1. **Primary (whole-system held out, `C2_loso` vs `C0_loso`):** For each OpenRCA 2.0 system (`ORCA2-TT`, `ORCA2-HS`, `ORCA2-OTEL`), train on `RE2` plus the other two OpenRCA 2.0 systems, score the held-out system (`437` faulty + `437` healthy windows). Compare 75 features (`C2_loso`) against the exact 69-feature baseline (`C0_loso`). Also report the strictly unseen systems (`ORCA2-HS` + `ORCA2-OTEL`, `n=168`) because Train Ticket also appears in `RE2-TT`.
2. **Secondary (`C2_re2only` vs `M5E_knn_gated_oof_v3_jsd_min10`):** Train strictly on `RE2` with 75 features; evaluate 5-fold event-grouped `RE2` OOF (`270` + `270` healthy), zero-shot `RE3` (`90` + `90` healthy), zero-shot OpenRCA 2.0 (`437` + `437` healthy), and `RE2` LOFO (`270`).

### Pre-Committed Acceptance / Promotion Rules

All four rules must pass for the 75-feature recipe to replace the 69-feature baseline (and `C2_re2only` to be considered for a `m5_prod_v4` bundle):

1. **Whole-system-held-out overall gain:** On leave-one-system-out OpenRCA 2.0 (`n=437`), `C2_loso` Acc@1 is higher than `C0_loso`, and the 95% paired bootstrap CI (10,000 resamples, seed `42`) excludes `0`.
2. **`PodFailure` gain without non-`PodFailure` collapse:** On leave-one-system-out `PodFailure` (`n=102`), `C2_loso` Acc@1 improves by at least `+0.10`; on non-`PodFailure` (`n=335`), Acc@1 drops by at most `0.02`.
3. **RCAEval regression guard:** `C2_re2only` Acc@1 falls by at most `0.01` on `RE2` OOF (`n=270`) and at most `0.02` on `RE3` zero-shot (`n=90`) vs `M5E_knn_gated_oof_v3_jsd_min10`.
4. **Milestone 21 false-alarm rule:** With `min_top_score` set to the 95th percentile on quiet `RE2` healthy windows (`alpha=0.05`) and the dual gate `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517`, healthy-window culprit-naming rate is **not higher** than baseline on any of `re2_healthy` (`270`), `re3_healthy` (`90`), or `orca_healthy` (`437`) — checked for both `C2_loso` vs `C0_loso` and `C2_re2only` vs `M5E_knn_gated_oof_v3_jsd_min10`. Note: for `C2_loso` vs `C0_loso`, the threshold for each LOSO fold is calibrated on `re2_healthy` scored by the matching `RE2`-trained model (fixed across systems) — specifically, `C2_re2only` OOF on `re2_healthy` for `C2_loso`, and `M5E_v3` OOF on `re2_healthy` for `C0_loso`, avoiding peeking at `orca_healthy` when setting thresholds.

## Results

_Pending evaluation._
