# Milestone 23: Trained upload scorer and 10-minute-baseline healthy false-alarm audit

## Protocol

Written and committed **before** running any evaluation or editing `adapter.py` / `service.py`. Gate thresholds remain strictly unchanged (`HEALTHY_EXCEEDANCE_THRESHOLD = 0.41203703703703703`, `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517`, `min_top_score = 0.590887` from `artifacts/m5_prod_v3/manifest.json` for calibrated `m5_core_no_torch_v3`, and `0.35` for uncalibrated `generic_unsupervised_multimodal_v1`).

### Why `torch` is not used

Core OpsWeave keeps `torch` out of `pyproject.toml` and `uv.lock`. `artifacts/m5_prod_v3/` already contains two pure-core trained models plus the shift gate:

- `pooled_re2_lgbm.joblib` (LightGBM, 69 `shared_e6_features`)
- `pooled_re2_platt_lr.joblib` (Platt-calibrated logistic regression, 69 `shared_e6_features`)
- `SchemaKnnShiftGate` (`schema_knn_ref_z.npy` + `manifest.json["schema_knn_gate"]`, pure NumPy)

Candidate **`m5_core_no_torch_v3`** applies the exact same pre-injection `SchemaKnnShiftGate` without the `torch` listwise neural ranker:

- In-domain (`not is_shifted`): `0.5 * p_lgbm + 0.5 * p_platt_lr`
- Shifted (`is_shifted`): `p_lgbm` (drops Platt-LR, matching `m5_prod_v3`)

### Longer-baseline healthy recordings (`>= 10 min`)

All `360` `RCAEval` `RE2` and `RE3` cases have pre-injection healthy durations of `720 s` (`12 min`, `RE2-OB/SS/TT`, `RE3-OB/SS`) or `900 s` (`15 min`, `RE3-TT`). Slicing strictly `time < inject_time` and placing `pretend_alert = start_s + 600` yields real healthy recordings with **exactly `10.0 min` (`600 s`) baselines** followed by `2.0 min` (`120 s`) or `5.0 min` (`300 s`) healthy post-alert windows:

- **`generic_unsupervised_multimodal_v1` (current upload formula):** evaluated on **all `360`** `10-min`-baseline healthy windows via `build_signal_input_from_files`.
- **`m5_core_no_torch_v3` vs `generic_unsupervised_multimodal_v1` (paired, full multimodal):** evaluated on a **deterministic `60`-window subset** (first `10` sorted cases per suite across all `6` suites: `RE2-OB`, `RE2-SS`, `RE2-TT`, `RE3-OB`, `RE3-SS`, `RE3-TT`), using `analyze_case_metrics` + `analyze_case_logs` + `analyze_case_traces` + `_topology_features_for_case` and the exact `m5_prod_v3` core artifacts.

### Pre-Committed Adoption Rules

Replace `generic_unsupervised_multimodal_v1` as the default upload scorer with `m5_core_no_torch_v3` (retaining graceful fallback to the formula if `artifacts/m5_prod_v3/` is missing) **only if all three hold**:

1. **Unseen external accuracy (OpenRCA 2.0, `n=437`):** `m5_core_no_torch_v3` beats `generic_unsupervised_multimodal_v1` (`0.3593`) on Acc@1 with the 95% paired bootstrap CI (10,000 resamples, seed `42`) excluding `0`.
2. **Healthy `10-min`-baseline false alarms (`n=60` paired; unchanged thresholds):** `m5_core_no_torch_v3` names strictly fewer false culprits than `generic_unsupervised_multimodal_v1`, with rate `<= 0.10` on the `60` `10-min`-baseline healthy recordings and `<= 0.15` on `orca_healthy` (`n=437`).
3. **RCAEval sanity (`RE2` OOF `270`, `RE3` zero-shot `90`):** `m5_core_no_torch_v3` achieves Acc@1 `>= 0.85` on `RE2` OOF and `>= 0.75` on `RE3` zero-shot, with healthy false-alarm rate `<= 0.06` on both `re2_healthy` (`270`) and `re3_healthy` (`90`).

Also note: if `min_top_score` is explicitly passed by an API caller, it is respected; only the server default differs between calibrated (`0.590887` via `recommended_min_top_score_for_model`) and uncalibrated (`0.35`) scorers. No gate threshold constant is altered.

## Results

_Pending evaluation._
