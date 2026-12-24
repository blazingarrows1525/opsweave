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

_Pending evaluation._
