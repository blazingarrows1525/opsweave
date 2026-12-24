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

Output JSON: `experiments/evaluation/m27_lambdarank_factorial_v1/results.json` (protocol committed at `4f939b0`). Runtime: `497.42 s`.

### Full factorial table (`RE2`-trained only, `LambdaRank` ON for all M26/M27 rows)

| Model | 7 raw | +16 rel | +6 sil | `RE2` (270) | `LOFO` (270) | `RE3` ZS (90) | `ORCA2` (437) | `Nezha` (101) | `EXT` (538) | `min_top` | Healthy FA `(RE2, RE3, ORCA2)` |
|---|:-:|:-:|:-:|---:|---:|---:|---:|---:|---:|---:|---|
| `m5e_v3` (baseline, tri) | yes | no | no | `0.9333` | `0.9444`* | `0.8222` | `0.4966` | `0.3267` | `0.4647` | `0.5909` | `4/270`, `5/90`, `42/437` (`0.0961`) |
| `m26b_lambdarank_69f` | **yes** | no | no | `0.9407` | — | `0.7889` | `0.5103` | `0.3168` | `0.4740` | `0.4171` | `2/270`, `1/90`, **`31/437` (`0.0709`)** |
| `m27a_rel_only_85f` | **yes** | yes | no | `0.9407` | — | `0.8111` | `0.5080` | `0.3366` | `0.4758` | `0.4595` | `4/270`, `2/90`, **`31/437` (`0.0709`)** |
| `m27a_core` (no `torch`) | **yes** | yes | no | **`0.9444`** | — | `0.7222` | `0.5172` | **`0.3762`** | `0.4907` | `0.4128` | `3/270`, `1/90`, **`18/437` (`0.0412`)** |
| `m26c_invariant_84f` | **no** | yes | yes | `0.9333` | `0.9370`** | **`0.8556`** | `0.5126` | `0.3267` | `0.4777` | `0.4796` | `3/270`, `2/90`, `55/437` (`0.1259`) |
| **`m27b_drop7_rel_78f`** | **no** | yes | no | `0.9259` | `0.9407` | **`0.8556`** | `0.5080` | `0.3366` | `0.4758` | `0.4872` | `3/270`, `2/90`, `56/437` (`0.1281`) |
| `m27b_core` (no `torch`) | **no** | yes | no | `0.9444` | `0.9259` | `0.7667` | `0.5309` | `0.3663` | **`0.5000`** | `0.3954` | `4/270`, `1/90`, `66/437` (`0.1510`) |
| `m27c_drop7_silence_68f` | **no** | no | yes | `0.9407` | — | **`0.8556`** | `0.5126` | `0.2970` | `0.4721` | `0.4470` | `2/270`, `1/90`, `50/437` (`0.1144`) |
| `m27c_core` (no `torch`) | **no** | no | yes | `0.9407` | — | `0.7778` | `0.5149` | `0.3564` | `0.4851` | `0.3760` | `3/270`, `0/90`, `51/437` (`0.1167`) |

\* `m5e_v3` `LOFO` from `experiments/fusion/m5_prod_oof_v3/results.json`. \** `m26c` `LOFO` from `experiments/evaluation/m26_invariant_lambdarank_v1/results.json`.

### Paired differences (`m27b_drop7_rel_78f - m5e_v3`)

| Set | n | Acc@1 change | 95% CI | Newly right / wrong |
|---|---:|---:|---|---|
| `RE2` OOF | 270 | `-0.0074` | `[-0.0259, 0.0111]` | `2 / 4` |
| `RE3` zero-shot | 90 | **`+0.0333`** | `[0.0000, 0.0778]` | `3 / 0` |
| `OpenRCA 2.0` | 437 | `+0.0114` | `[-0.0092, 0.0320]` | `13 / 8` |
| `Nezha` | 101 | `+0.0099` | `[-0.0396, 0.0594]` | `4 / 3` |
| **Pooled external** | **538** | `+0.0112` | `[-0.0074, 0.0316]` | `17 / 11` |

### Promotion decision (primary candidate `m27b_drop7_rel_78f` only)

| Rule | Result | Detail |
|---|---|---|
| 1. `RE2` OOF & `LOFO` retention (`>= -0.01`) | **PASS** | `0.9259` (`-0.0074`), `LOFO` `0.9407` (`-0.0037`) |
| 2. `RE3` zero-shot retention (`>= 0.8222`) | **PASS** | **`0.8556`** (`+0.0333`, `3` right / `0` wrong) |
| 3. External pooled gain (CI `> 0`) & no slice `< -0.01` | **FAIL** | `+0.0112` `[-0.0074, 0.0316]` (CI includes `0`) |
| 4. Healthy FA not higher on any set | **FAIL** | `re2` `3 <= 4`, `re3` `2 <= 5`, `orca_healthy` rose `42 → 56` (`0.0961 → 0.1281`) |

**`m27b_drop7_rel_78f` is NOT promoted.** `artifacts/m5_prod_v3/` (`M5E_knn_gated_oof_v3_jsd_min10`) remains the served production bundle, unchanged.

### Causal discovery (clean separation across all 6 factorial cells)

The `6` silence columns did **not** cause `m26c`'s `orca_healthy` false-alarm spike — **dropping the `7` raw count/degree columns (`RAW_SCALE_COLS`) did**:

- Every **keep-7** `LambdaRank` variant held `orca_healthy` at **`31/437` (`0.0709`)** (`m26b`, `m27a`) and **`18/437` (`0.0412`)** in zero-`torch` `m27a_core`, vs `42/437` (`0.0961`) for `m5e_v3`.
- Every **drop-7** `LambdaRank` variant pushed `orca_healthy` to **`50–56/437` (`0.1144–0.1281`)** (`51–66/437` in `*_core`) — while simultaneously pushing every 4-way variant's `RE3` zero-shot Acc@1 to **`0.8556`**.

That explains the trade-off completely: the raw count columns (`log_norm_count`, `trace_norm_spans`, `n_metrics`, `topo_*_degree`) act as a **low-volume confidence calibrator** against noisy short-baseline healthy windows (`2.5 min`), whereas removing them improves ranking transfer on `RE3` code faults. A clean next backend design (separate from this experiment) is **decoupling ordering from abstention**: rank candidates with a scale-free model (`drop-7`), and calibrate the abstention gate using a low-volume-aware confidence model (`keep-7` `LambdaRank`).

## Commands

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_m27_lambdarank_factorial.py
```
