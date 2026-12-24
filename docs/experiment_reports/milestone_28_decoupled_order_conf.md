# Milestone 28: Decoupled ordering (`drop-7`) and low-volume confidence gate (`keep-7` `LambdaRank`)

## Protocol

Written and committed **before** computing any M28 gated score. Reuses the already-evaluated `RE2`-trained OOF/zero-shot predictions from `experiments/evaluation/m27_lambdarank_factorial_v1/scores.parquet` (zero retraining, zero leakage from `RE3`, `OpenRCA 2.0`, or `Nezha`).

### Architecture

Milestone 27 proved a clean causal separation:
- **Dropping the `7` raw count/degree cols (`m27b_drop7_rel_78f`)** lifted `RE3` zero-shot ranking to **`0.8556`**, `OpenRCA 2.0` to `0.5080`, and `Nezha` to `0.3366`, but pushed `orca_healthy` FA to `56/437`.
- **Keeping the `7` raw count/degree cols (`m27a_rel_only_85f` / `m27a_core`)** preserved the low-volume confidence signal and slashed `orca_healthy` FA to **`31/437`** (`18/437` zero-`torch` `m27a_core`).

**Primary candidate `M28_decoupled`:**
- **Ordering:** `m27b_drop7_rel_78f` (`p_order`; ranks candidates, determines `top_svc` and `margin`).
- **Sufficiency gate (zero new thresholds):** `SUPPORTED_HYPOTHESIS` iff **both**:
  1. `p_order` passes `evaluate_evidence_sufficiency` with its own quiet-`RE2` `alpha=0.05` `min_top_score` and `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517`, **AND**
  2. `p_conf` (`m27a_rel_only_85f`) passes `evaluate_evidence_sufficiency` with its own quiet-`RE2` `alpha=0.05` `min_top_score` and `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517`.

Diagnostics logged alongside (NOT eligible for promotion in M28):
- `M28_diag_core_conf`: `m27b_drop7_rel_78f` order + `m27a_core` (zero-`torch`) conf gate.
- `M28_diag_all_core`: `m27b_core` order + `m27a_core` conf gate (100% zero-`torch`).
- `M28_diag_consensus`: `M28_decoupled` plus `argmax(p_order) == argmax(p_conf)`.

### Pre-Committed Promotion Rules (primary candidate `M28_decoupled` only)

Promote `M28_decoupled` (`artifacts/m5_prod_v4/`, storing both `prob_calibrated` for ordering and `conf_prob_calibrated` for gating while preserving `m5_prod_v1/v2/v3` untouched) **only if all four hold**:

1. **`RE2` retention:** `RE2` OOF (`270`) Acc@1 `>= 0.9233`, `LOFO` (`270`) `>= 0.9344`, and `RE2` `Acc@1|answered >= 0.97`.
2. **`RE3` zero-shot:** `RE3` Acc@1 `>= 0.8222` and `RE3` `Acc@1|answered >= 0.90`.
3. **External transfer:** `OpenRCA 2.0` (`437`) Acc@1 `>= 0.4966`, `Nezha` (`101`) `>= 0.3267`, pooled `EXT` (`538`) `> 0.4647`, `OpenRCA 2.0` `Acc@1|answered >= 0.6842`, and `Nezha` `Acc@1|answered >= 0.90`.
4. **Healthy false alarms:** `re2_healthy <= 4/270`, `re3_healthy <= 5/90`, and `orca_healthy` **strictly below** `M5E_v3` (`< 42/437`).

## Results

Output JSON: `experiments/evaluation/m28_decoupled_gate_v1/results.json` (protocol committed at `01af18f`).
Promoted bundle: `artifacts/m5_prod_v4/` (`M5F_decoupled_lambdarank_v4_jsd_min10`, `experiments/fusion/m5_prod_oof_v4/results.json`).

### Unfiltered Acc@1 & decoupled dual-gate performance (`RE2`-trained only)

| Model | `RE2` (270) | `RE3` ZS (90) | `ORCA2` (437) | `Nezha` (101) | `EXT` (538) | Healthy FA `(RE2, RE3, ORCA2)` |
|---|---:|---:|---:|---:|---:|---|
| `m5e_v3_baseline` | `0.9333` | `0.8222` | `0.4966` | `0.3267` | `0.4647` | `4/270`, `5/90`, `42/437` (`0.0961`) |
| **`m28_decoupled_primary`** | `0.9259` | **`0.8556`** | **`0.5080`** | **`0.3366`** | **`0.4758`** | **`3/270` (`0.0111`), `2/90` (`0.0222`), `31/437` (`0.0709`)** |
| `m28_diag_core_conf` (diag) | `0.9259` | `0.8556` | `0.5080` | `0.3366` | `0.4758` | `2/270` (`0.0074`), `1/90` (`0.0111`), `17/437` (`0.0389`) |
| `m28_diag_all_core` (diag) | `0.9444` | `0.7667` | `0.5309` | `0.3663` | `0.5000` | `2/270` (`0.0074`), `1/90` (`0.0111`), `17/437` (`0.0389`) |
| `m28_diag_consensus` (diag) | `0.9259` | `0.8556` | `0.5080` | `0.3366` | `0.4758` | `3/270`, `2/90`, `31/437` (`0.0709`) |

Coverage / `Acc@1|answered`:
- `m5e_v3_baseline`: `RE2` `0.881` / `0.983`, `RE3` `0.667` / `0.917`, `ORCA2` `0.609` / `0.684`, `Nezha` `0.198` / `0.950`
- **`m28_decoupled_primary` (`m5_prod_v4`):** `RE2` `0.867` / **`0.987`**, `RE3` `0.444` / `0.900`, `ORCA2` `0.572` / **`0.720`**, `Nezha` `0.148` / `0.933`
- `m28_diag_core_conf`: `RE2` `0.870` / `0.979`, `RE3` `0.344` / `0.903`, `ORCA2` `0.538` / `0.706`, `Nezha` `0.099` / **`1.000`**
- `m28_diag_all_core`: `RE2` `0.852` / `0.987`, `RE3` `0.422` / `0.737`, `ORCA2` `0.572` / `0.684`, `Nezha` `0.099` / **`1.000`**

Thresholds (quiet-`RE2` `alpha=0.05`, unchanged `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517`):
- Ordering (`m27b_drop7_rel_78f`): `recommended_min_top_score = 0.48715`
- Confidence (`m27a_rel_only_85f`): `recommended_conf_min_top_score = 0.459535`

### Promotion decision

| Rule | Result | Detail |
|---|---|---|
| 1. `RE2` OOF `>= 0.9233`, `LOFO >= 0.9344`, `Acc@1|ans >= 0.97` | **PASS** | `0.9259`, `LOFO` `0.9407`, `0.987` |
| 2. `RE3` Acc@1 `>= 0.8222`, `Acc@1|ans >= 0.90` | **PASS** | **`0.8556`**, `0.900` |
| 3. `ORCA2 >= 0.4966`, `Nezha >= 0.3267`, `EXT > 0.4647`, `Acc@1|ans` floors | **PASS** | `0.5080` (`0.720`), `0.3366` (`0.933`), `0.4758` |
| 4. `re2 <= 4/270`, `re3 <= 5/90`, `orca < 42/437` | **PASS** | **`3/270`**, **`2/90`**, **`31/437`** |

**`m28_decoupled_primary` IS PROMOTED as `artifacts/m5_prod_v4/` (`M5F_decoupled_lambdarank_v4_jsd_min10`).** `artifacts/m5_prod_v1/`, `m5_prod_v2/`, and `m5_prod_v3/` remain untouched. Note: honest trade-off — `RE3` coverage dropped from `0.667` to `0.444` (and `Nezha` from `0.198` to `0.148`) in exchange for higher `RE3` Acc@1 (`+3.34 pts`), higher `ORCA2` precision (`+3.6 pts`), and sharply lower healthy false alarms across every dataset (`-25%` `RE2`, `-60%` `RE3`, `-26%` `ORCA2`).

## Commands

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_m28_decoupled_gate.py
.\.venv\Scripts\python.exe scripts\build_m5_prod_v4_bundle.py
```
