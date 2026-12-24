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

Output JSON: `experiments/evaluation/m22_silence_features_v1/results.json` (protocol fixed at commit `db08162`).
Reproduction check: `C0_loso` scored `0.4577` on OpenRCA 2.0 (`m21_part3_p_c1_acc_at_1 = 0.4577`, diff `0.0`).

### Primary: whole-system held out (`C0_loso` 69f vs `C2_loso` 75f)

| Subset | n | `C0_loso` (69f) | `C2_loso` (75f) | Change [95% CI] |
|---|---:|---:|---:|---|
| All OpenRCA 2.0 | 437 | `0.4577` [0.4115, 0.5045] | `0.4622` [0.4160, 0.5091] | `+0.0046` [-0.0160, 0.0252] |
| `PodFailure` | 102 | `0.0588` [0.0272, 0.1224] | `0.0784` [0.0403, 0.1472] | `+0.0196` [0.0000, 0.0490] |
| Non-`PodFailure` | 335 | `0.5791` [0.5256, 0.6308] | `0.5791` [0.5256, 0.6308] | `+0.0000` [-0.0239, 0.0239] |
| Strictly unseen (`HS` + `OTEL`) | 168 | `0.3512` [0.2831, 0.4260] | `0.3690` [0.2998, 0.4442] | `+0.0179` [-0.0179, 0.0536] |

Diagnostic: `c2_trees_loso_75f` (no neural part) scored `0.4737` [0.4273, 0.5205] (`ORCA2-HS` `0.3676`, `ORCA2-OTEL` `0.5000`, `ORCA2-TT` `0.5204`).
At 5% false alarms (optimistic, threshold fitted on `orca_healthy`): `C0_loso` answered `0.3936` (`0.6221` Acc@1), `C2_loso` answered `0.4439` (`0.6134` Acc@1), `c2_trees_loso_75f` answered `0.3707` (`0.6852` Acc@1).

### Secondary: `RE2`-trained only (`M5E_v3` vs `C2_re2only`)

| Eval set | n | `M5E_v3` (69f) | `C2_re2only` (75f) | Change [95% CI] |
|---|---:|---:|---:|---|
| `RE2` 5-fold OOF | 270 | `0.9333` [0.8971, 0.9574] | `0.9370` [0.9015, 0.9603] | `+0.0037` [-0.0074, 0.0185] |
| `RE3` zero-shot | 90 | `0.8222` [0.7306, 0.8875] | `0.8333` [0.7431, 0.8963] | `+0.0111` [0.0000, 0.0333] |
| OpenRCA 2.0 zero-shot | 437 | `0.4966` [0.4499, 0.5433] | `0.4943` [0.4477, 0.5410] | `-0.0023` [-0.0137, 0.0092] |
| `RE2` LOFO (`C2_re2only`) | 270 | — | `0.9407` [0.9059, 0.9632] | — |

### Dual-gate healthy-window culprit-naming rates (Milestone 21 false-alarm rule)

| Model (`min_top_score`) | `re2_healthy` (270) | `re3_healthy` (90) | `orca_healthy` (437) | `RE3` fault cov / Acc@1\|ans |
|---|---:|---:|---:|---|
| `M5E_v3` (`0.590887`) | `4/270` (`0.0148`) | `5/90` (`0.0556`) | `42/437` (`0.0961`) | `0.6667` / `0.9167` |
| `C2_re2only` (`0.627759`) | `5/270` (`0.0185`) | `5/90` (`0.0556`) | `34/437` (`0.0778`) | `0.6000` / `0.9815` |
| `C0_loso` (`0.590887`) | — | — | `69/437` (`0.1579`) | — |
| `C2_loso` (`0.627759`) | — | — | `67/437` (`0.1533`) | — |

### Promotion decision

| Rule | Result | Detail |
|---|---|---|
| 1. LOSO overall gain (CI excludes 0) | **FAIL** | `+0.0046` [-0.0160, 0.0252] |
| 2. `PodFailure` `+0.10` & non-`PodFailure` `>= -0.02` | **FAIL** | `PodFailure` `+0.0196` (non-`PodFailure` `0.0000`) |
| 3. `RE2` `>= -0.01` & `RE3` `>= -0.02` | **PASS** | `RE2` `+0.0037`, `RE3` `+0.0111` |
| 4. Healthy FA not higher on any set | **FAIL** | LOSO `orca_healthy` improved (`69 -> 67`), `re2_healthy` rose by 1 (`4/270 -> 5/270`) |

**`C2` is NOT promoted.** `artifacts/m5_prod_v3/` remains unchanged as the served bundle.

### Why `C2_loso` missed `PodFailure` (exploratory diagnostic, after results were read)

- Alone, `trace_excess_drop_log` ranks the `PodFailure` root #1 in **`86/102` (`0.843`)** cases (`ORCA2-HS`: `77/82` = `0.94`, `ORCA2-OTEL`: `6/13` = `0.46`, `ORCA2-TT`: `3/7` = `0.43`), and is positive on the root in `99%` of `PodFailure` cases.
- Yet `C2_loso` scored **`0/82` (`0.000`)** on `ORCA2-HS` `PodFailure` (`ORCA2-OTEL` improved `4/13 -> 6/13`, `ORCA2-TT` stayed `2/7`).
- Reason: `82/102` (`80%`) of all `PodFailure` cases live in `ORCA2-HS`. When `ORCA2-HS` is held out, only `20/571` (`3.5%`) training incidents are `PodFailure` (`RE2` has `0`, `ORCA2-TT` has `7` where cluster-wide median trace ratio collapses to `0.02`, and `ORCA2-OTEL` has `13`). On `healthy` windows, `99%` also have at least one service with `trace_excess_drop_log > 0` due to small fluctuations. Thus appending silence columns to the existing imbalanced supervised ranker is insufficient on its own; a dedicated dead-service/disappearance detector or `PodFailure`-balanced training recipe would need its own pre-committed experiment.

## Commands

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_m22_silence_features.py
```
