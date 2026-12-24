# Milestone 27: Factorial isolation of LambdaRank healthy-window false alarms (`m5_prod_v4` candidate)

## Protocol

Written and committed **before** training or scoring any M27 variant. All models are trained **strictly on `RE2`** (`270` cases: `RE2-OB`, `RE2-SS`, `RE2-TT`, seed `42`). `RE3` (`90`), `OpenRCA 2.0` (`437`), and `Nezha` (`101`) are strictly held-out evaluation sets.

### Question

In Milestone 26, adding Platt-calibrated `LGBMRanker` to the 69-feature set (`m26b_lambdarank`) cut healthy false alarms across every dataset (`2/270` `RE2`, `1/90` `RE3`, `31/437` `ORCA2`; `m26b_core`: `2/270`, `0/90`, `19/437`), whereas moving to the 84-feature set (`m26c_invariant_lambdarank` = `69 - 7 raw + 16 rel + 6 silence`) lifted `RE3` zero-shot to `0.8556` and `ORCA2` to `0.5126` (`m26c_core`: `0.5019` pooled external) **but raised `orca_healthy` FA to `55/437` (`63/437` core)**.

Three feature changes were bundled between `m26b` (`69f`) and `m26c` (`84f`):
1. Dropping the `7` raw system/cadence count shortcuts (`RAW_SCALE_COLS`).
2. Adding the `16` within-incident log/trace relative columns (`REL_FEATURE_COLS`).
3. Adding the `6` M22 peer-relative silence columns (`SILENCE_FEATURE_COLS`).

### Factorial Design (4-way `LambdaRank` blend fixed across all runs)

Reuses the exact `m26` blend (`0.25` each of `LGBM`, `LambdaRank`, `Platt-LR`, `Listwise` in-domain; `1/3` each of `LGBM`, `LambdaRank`, `Listwise` when `SchemaKnnShiftGate` flags shift), comparing against stored `M26` anchors (`m5e_v3`, `m26b_lambdarank`, `m26c_invariant_lambdarank`):

- **Ablation `m27a_rel_only` (`85f`):** `69 + 16 rel` (keeps `7` raw, drops `6` silence).
- **Primary candidate `m27b_drop7_rel` (`78f`):** `69 - 7 raw + 16 rel` (drops `7` raw and `6` silence).
- **Ablation `m27c_drop7_silence` (`68f`):** `69 - 7 raw + 6 silence` (drops `7` raw and `16` rel).
- Core (zero-`torch`) companion `*_core` is logged for each variant as a diagnostic.

### Pre-Committed Promotion Rules (applies ONLY to primary candidate `m27b_drop7_rel`, `78f`)

Promote `m27b_drop7_rel` as `artifacts/m5_prod_v4/` (leaving `v1`/`v2`/`v3` untouched) **only if all four hold**:

1. **`RE2` retention:** `RE2` 5-fold event-grouped OOF (`270`) and `RE2` LOFO (`270`) Acc@1 each fall by at most `0.01` vs `M5E_v3` (`0.9333` OOF, `0.9444` LOFO).
2. **`RE3` zero-shot retention:** `RE3` zero-shot (`90`) Acc@1 is `>= 0.8222`.
3. **External transfer gain:** On pooled external sets (`OpenRCA 2.0` `437` + `Nezha` `101` = `538`), `m27b_drop7_rel` beats `M5E_v3` (`0.4647`) with 95% paired bootstrap CI (10,000 resamples, seed `42`) excluding `0`, and neither `OpenRCA 2.0` nor `Nezha` drops by more than `0.01`.
4. **Healthy false-alarm rule:** With quiet-`RE2` `alpha=0.05` `min_top_score` and unchanged `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517`, healthy-window culprit-naming rate is **not higher** than `M5E_v3` on any of `re2_healthy` (`<= 4/270`), `re3_healthy` (`<= 5/90`), or `orca_healthy` (`<= 42/437`).

## Results

_Pending evaluation._
