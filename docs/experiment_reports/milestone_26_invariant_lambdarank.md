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

_Pending evaluation._
