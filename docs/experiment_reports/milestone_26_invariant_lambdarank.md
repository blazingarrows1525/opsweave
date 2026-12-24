# Milestone 26: System-invariant features and group-wise LambdaRank (`m5_prod_v4` candidate)

## Protocol

Written and committed **before** training or scoring any candidate. All models are trained **strictly on `RE2`** (`270` cases: `RE2-OB`, `RE2-SS`, `RE2-TT`). `RE3` (`90`), `OpenRCA 2.0` (`437`), and `Nezha` (`101`) are strictly held-out evaluation sets — never trained on and never used to tune hyperparameters or blend weights.

### Hypotheses

1. **System/cadence shortcuts:** `m5_prod_v3` feeds 7 raw count/size columns (`n_metrics`, `log_norm_count`, `log_fault_count`, `trace_norm_spans`, `trace_fault_spans`, `topo_in_degree`, `topo_out_degree`) into the ranker and omits within-incident relative normalizations for log and trace anomaly signals. Dropping those 7 shortcuts from the ranker (while keeping them for `SchemaKnnShiftGate`), adding `_rel_max` and `_rank_pct` for 8 core log/trace signals (`16` cols), and adding the 6 M22 peer-relative silence columns yields **84 invariant features**.
2. **1-of-K ranking objective inside core LightGBM:** Binary `LGBMClassifier` treats candidates independently across apps of size `10` to `69`, and removing `torch` (`m5_core_no_torch_v3`, M23) dropped `RE3` zero-shot from `0.8222` to `0.6778`. Adding a group-wise `LGBMRanker` (`lambdarank`, grouped by incident, Platt-calibrated via inner `GroupKFold` on training folds only so healthy windows stay low-probability) optimizes the 1-of-K objective directly in lean core dependencies.

### Exact Feature & Model Definitions (zero tuning)

- **7 raw columns dropped from ranker only:** `n_metrics`, `log_norm_count`, `log_fault_count`, `trace_norm_spans`, `trace_fault_spans`, `topo_in_degree`, `topo_out_degree`. (Retained for `SchemaKnnShiftGate`.)
- **16 within-incident relative columns added:** `<c>_rel_max` (`vals / max(abs(vals))`, `0` if max is `0`, clipped to `[-1, 1]`) and `<c>_rank_pct` (`rank(pct=True, method="average")`, `0` if the modality is absent on all candidates in the incident) for:
  - Logs (`has_logs`): `log_template_jsd`, `log_err_rate_delta`, `log_unseen_template_ratio`
  - Traces (`has_traces`): `trace_self_p95_log_ratio`, `trace_self_rz_peak`, `trace_error_rate_delta`, `trace_leaf_error_ratio`, `trace_slowest_span_share`
- **6 peer-relative silence columns added:** `SILENCE_FEATURE_COLS` (`opsweave.common.silence`).
- **Total invariant feature count:** `69 - 7 + 16 + 6 = 84`.

### Candidates & Ablations (all trained on `RE2` only, seed `42`)

- **Baseline (`M5E_v3`):** stored `artifacts/m5_prod_v3/` (`69` features).
- **Ablation `M26_A_invariant`:** `84` features, exact `M5E_v3` recipe (in-domain `1/3` LGBM + `1/3` Platt-LR + `1/3` Listwise; shifted `0.35` LGBM + `0.65` Listwise).
- **Ablation `M26_B_lambdarank`:** `69` features + Platt-calibrated `LGBMRanker` (in-domain `1/4` each of LGBM, LambdaRank, Platt-LR, Listwise; shifted `1/3` each of LGBM, LambdaRank, Listwise).
- **Primary candidate `M26_C_invariant_lambdarank`:** `84` features + Platt-calibrated `LGBMRanker` (same fixed 4-way / 3-way shift-gated blend).
- **Diagnostic core companion `M26_C_core` (zero `torch`):** `84` features, in-domain `1/3` each of LGBM, LambdaRank, Platt-LR; shifted `0.5` LGBM + `0.5` LambdaRank.

### Pre-Committed Promotion Rules (applies ONLY to primary candidate `M26_C`)

Promote `M26_C` as `artifacts/m5_prod_v4/` (leaving `v1`/`v2`/`v3` untouched) **only if all four hold** (`M26_A`, `M26_B`, and `M26_C_core` are reported strictly as ablations/diagnostics):

1. **`RE2` retention:** `RE2` 5-fold event-grouped OOF (`n=270`) and `RE2` LOFO (`n=270`) Acc@1 each fall by at most `0.01` vs `M5E_v3` (`0.9333` OOF, `0.9444` LOFO).
2. **`RE3` zero-shot retention:** `RE3` zero-shot (`n=90`) Acc@1 is `>= 0.8222` (no drop vs `M5E_v3`).
3. **External transfer gain:** On pooled external sets (`OpenRCA 2.0` `437` + `Nezha` `101` = `538`), `M26_C` Acc@1 beats `M5E_v3` with the 95% paired bootstrap CI (10,000 resamples, seed `42`) excluding `0`, AND neither `OpenRCA 2.0` nor `Nezha` drops by more than `0.01`.
4. **Milestone 21 false-alarm rule:** Using the quiet-`RE2` `alpha=0.05` threshold and unchanged `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517`, healthy-window culprit-naming rate is **not higher** than `M5E_v3` on any of `re2_healthy` (`<= 4/270`), `re3_healthy` (`<= 5/90`), or `orca_healthy` (`<= 42/437`).

## Results

Output JSON: `experiments/evaluation/m26_invariant_lambdarank_v1/results.json` (protocol committed at `cf3f672`). Runtime: `486.65 s`.

### Unfiltered Acc@1 & dual-gate healthy false-alarm rates (`RE2`-trained only)

| Model | `RE2` (270) | `LOFO` (270) | `RE3` ZS (90) | `ORCA2` (437) | `Nezha` (101) | `EXT` (538) | `min_top` | Healthy FA `(RE2, RE3, ORCA2)` |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `m5e_v3` (baseline, 69f) | `0.9333` | `0.9444`* | `0.8222` | `0.4966` | `0.3267` | `0.4647` | `0.5909` | `4/270` (`0.0148`), `5/90` (`0.0556`), `42/437` (`0.0961`) |
| `m26a_invariant` (84f, tri) | `0.9370` | — | `0.8444` | `0.4943` | `0.3168` | `0.4610` | `0.6724` | `7/270` (`0.0259`), `5/90` (`0.0556`), `46/437` (`0.1053`) |
| `m26b_lambdarank` (69f, 4-way) | `0.9407` | — | `0.7889` | `0.5103` | `0.3168` | `0.4740` | `0.4171` | `2/270` (`0.0074`), `1/90` (`0.0111`), `31/437` (`0.0709`) |
| `m26b_core` (69f, no `torch`) | `0.9370` | — | `0.7000` | `0.5172` | `0.3366` | `0.4833` | `0.3900` | `2/270` (`0.0074`), `0/90` (`0.0000`), `19/437` (`0.0435`) |
| **`m26c_invariant_lambdarank`** (84f, 4-way) | `0.9333` | `0.9370` | **`0.8556`** | `0.5126` | `0.3267` | `0.4777` | `0.4796` | `3/270` (`0.0111`), `2/90` (`0.0222`), `55/437` (`0.1259`) |
| `m26c_core` (84f, no `torch`) | `0.9407` | `0.9296` | `0.7667` | `0.5309` | `0.3762` | `0.5019` | `0.3938` | `4/270` (`0.0148`), `1/90` (`0.0111`), `63/437` (`0.1442`) |

\* `m5e_v3` `LOFO` (`0.9444`) is the stored Milestone 20 figure from `experiments/fusion/m5_prod_oof_v3/results.json`.

### Paired differences (`M26_C - M5E_v3`)

| Set | n | Acc@1 change | 95% CI | Newly right / wrong |
|---|---:|---:|---|---|
| `RE2` OOF | 270 | `0.0000` | `[-0.0222, 0.0222]` | `4 / 4` |
| `RE3` zero-shot | 90 | **`+0.0333`** | `[0.0000, 0.0778]` | `3 / 0` |
| `OpenRCA 2.0` | 437 | `+0.0160` | `[-0.0046, 0.0366]` | `14 / 7` |
| `Nezha` | 101 | `0.0000` | `[-0.0495, 0.0495]` | `3 / 3` |
| **Pooled external** | **538** | `+0.0130` | `[-0.0056, 0.0316]` | `17 / 10` |

### Promotion decision (primary candidate `M26_C` only)

| Rule | Result | Detail |
|---|---|---|
| 1. `RE2` OOF & `LOFO` retention (`>= -0.01`) | **PASS** | `0.9333` (`0.0000`), `LOFO` `0.9370` (`-0.0074`) |
| 2. `RE3` zero-shot retention (`>= 0.8222`) | **PASS** | **`0.8556`** (`+0.0333`, `3` right / `0` wrong) |
| 3. External pooled gain (CI `> 0`) & no slice `< -0.01` | **FAIL** | `+0.0130` `[-0.0056, 0.0316]` (CI includes `0`) |
| 4. Healthy FA not higher on any set | **FAIL** | `re2_healthy` improved (`4 → 3`), `re3_healthy` improved (`5 → 2`), `orca_healthy` rose (`42 → 55`) |

**`M26_C` is NOT promoted.** `artifacts/m5_prod_v3/` (`M5E_knn_gated_oof_v3_jsd_min10`) remains the served production bundle, unchanged.

### Key ablation findings

- **Invariant relative features alone (`M26_A`)** raised `RE3` (`0.8222 → 0.8444`) and `RE2` (`0.9333 → 0.9370`) without improving external transfer (`0.4647 → 0.4610`) or healthy FA.
- **Platt-calibrated `LGBMRanker` alone (`M26_B`)** cut healthy FA sharply on **every** dataset (`2/270`, `1/90`, `31/437`; `m26b_core` reached `2/270`, `0/90`, `19/437`), lifted `RE2` (`0.9407`) and `ORCA2` (`0.5103`), and dipped `RE3` (`0.7889`).
- **Combined (`M26_C`)** achieved the highest `RE3` zero-shot score recorded (`0.8556`), while `m26c_core` (zero `torch`, diagnostic only) reached `0.9407` `RE2`, `0.5309` `ORCA2`, `0.3762` `Nezha`, and `0.5019` pooled external — recovering `RE3` from `0.6778` (M23) to `0.7667` (`1/90` `re3_healthy`). Note: `m26c_core` was not eligible for promotion under M26's pre-committed rules and had higher `orca_healthy` FA (`63/437 = 0.1442`).
- Next clean candidate for a future pre-committed experiment: **`M26_B` + `M26_C` calibration study** (specifically why `m26b_lambdarank` slashed `orca_healthy` to `31/437` while `m26c` rose to `55/437` — likely the silence columns interacting with `2.5-min` noisy windows!).

## Commands

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_m26_invariant_lambdarank.py
```
