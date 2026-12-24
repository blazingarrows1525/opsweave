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

Output JSON: `experiments/evaluation/m23_upload_scorer_v1/results.json` (protocol fixed at commit `2628ddb`). Gate thresholds remained strictly unchanged (`min_top_score`: `0.590887` core / `0.35` formula, `quiet_calibrated_min_top_score`: `0.746517`).

### External accuracy (`OpenRCA 2.0`, `n=437`, zero-shot)

| Scorer | Acc@1 [95% CI] | Acc@3 | MRR |
|---|---:|---:|---:|
| `generic_unsupervised_multimodal_v1` | `0.3593` [0.3157, 0.4053] | `0.5789` | `0.5022` |
| `m5_core_no_torch_v3` | **`0.5263`** [0.4795, 0.5727] | `0.6476` | `0.6165` |

Paired difference: `+0.1670` [0.1236, 0.2105] (`92` newly right, `19` newly wrong).

### `RCAEval` sanity (`m5_core_no_torch_v3`, zero `torch`)

| Set | n | Acc@1 [95% CI] | Acc@3 | MRR |
|---|---:|---:|---:|---:|
| `RE2` 5-fold event-grouped OOF | 270 | `0.9296` [0.8927, 0.9545] | `0.9889` | `0.9576` |
| `RE3` zero-shot | 90 | **`0.6778`** [0.5757, 0.7653] | `0.9667` | `0.8165` |

Dropping the `torch` listwise neural component hurts `RE3` zero-shot sharply (`0.8222` in `M5E_v3` -> `0.6778` in `m5_core_no_torch_v3`).

### Healthy-window false-alarm rates (unchanged thresholds)

| Evaluation | n | `generic_unsupervised_multimodal_v1` | `m5_core_no_torch_v3` |
|---|---:|---:|---:|
| `RE2` healthy (6-min base, M21) | 270 | — | `10/270` (`0.0370` [0.0202, 0.0668]) |
| `RE3` healthy (6-min base, M21) | 90 | — | `4/90` (`0.0444` [0.0174, 0.1088]) |
| `OpenRCA 2.0` healthy (2.5-min base) | 437 | `345/437` (`0.7895`, M21) | `26/437` (`0.0595` [0.0409, 0.0857]) |
| **`RCAEval` healthy, 10-min base (all)** | **360** | **`14/360` (`0.0389` [0.0233, 0.0642])** | — |
| `RCAEval` healthy, 10-min base (paired) | 60 | `0/60` (`0.0000` [0.0000, 0.0602]) | `0/60` (`0.0000` [0.0000, 0.0602]) |

Per-suite `10-min`-baseline false alarms for `generic_unsupervised_multimodal_v1`: `RE2-OB` `0/90`, `RE2-SS` `2/90`, `RE2-TT` `8/90`, `RE3-OB` `0/30`, `RE3-SS` `0/30`, `RE3-TT` `4/30`.
`m5_core_no_torch_v3` gate coverage / `Acc@1|answered`: `RE2` `0.8519` / `0.9913`, `RE3` `0.5111` / `0.6739`, `OpenRCA 2.0` `0.5950` / `0.6231`.
Per-upload extraction time for `m5_core_no_torch_v3`: median `4.981 s`, max `38.582 s`.
Tiny `examples/quickstart_incident` sanity check (formula): top candidate `shop:payment`, score `1.0`, `score_is_probability=False`.

### Adoption decision

| Rule | Result | Detail |
|---|---|---|
| 1. OpenRCA 2.0 beats formula (CI excludes 0) | **PASS** | `+0.1670` [0.1236, 0.2105] |
| 2. 10-min healthy FA strictly lower (`<= 0.10`) & `orca_healthy <= 0.15` | **FAIL** | Tied at `0/60` vs `0/60` on the paired subset (`orca_healthy` `0.0595` passed) |
| 3. `RE2 >= 0.85`, `RE3 >= 0.75`, healthy FA `<= 0.06` | **FAIL** | `RE2` `0.9296`, `RE3` `0.6778` (`< 0.75`); healthy FA passed (`0.0370`, `0.0444`) |

**Keep `generic_unsupervised_multimodal_v1` as the default lean-core upload scorer** — justified for now because: (1) on real `10-min`-baseline healthy recordings its false-alarm rate is `3.89%` (`14/360`, `0/60` paired), showing that the `78.95%` rate on OpenRCA 2.0 was heavily driven by short `2.5-min` baselines rather than solely the formula; (2) dropping `torch` degrades `RE3` zero-shot from `0.8222` to `0.6778`; and (3) Drain3 + full feature extraction adds `5–39 s` per upload. Caveat: short-baseline uploads (`< 10 min`) still face high false-alarm risk under the formula; a future opt-in trained upload mode (with `torch` or a non-neural ranker validated on `RE3`) plus a baseline-length warning is warranted.

## Commands

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_m23_upload_scorer.py
```
