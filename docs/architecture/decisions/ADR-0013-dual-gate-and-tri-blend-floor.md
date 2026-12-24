# ADR-0013: Dual-Gate Semantics & `TRI_BLEND_MIN_TOP_SCORE` (`M5C_tri_blend_oof_v2`)

- **Status:** Accepted
- **Date:** 2026-12-24
- **Evidence:** `experiments/fusion/m19_baseline_shift_gating_v1/results.json`

## Context & Self-Correction

In `M18b`, evaluating `p_tri_v2` with `min_top_score=0.4693` while keeping
`quiet_calibrated_min_top_score=0.746517` achieved `PL_RE2=1.11%` (`3/270`),
`PL_RE3=3.33%` (`3/90`), and `RE3 Acc@1|ans=0.9167`. A pre-commit audit in `M19b`
proved that **lowering `quiet_calibrated_min_top_score` to `0.4693`** breaks the gate
(`PL_RE2=6.67%`, `PL_RE3=13.33%` under Rule B; `5.56%`/`11.11%` under Rule C).

## Decision

1. **Keep `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517` completely unchanged** for quiet windows
   (`incident_exceedance <= 0.412037`).
2. Add `TRI_BLEND_MIN_TOP_SCORE = 0.4693` and `recommended_min_top_score_for_model(model_id)`
   in `src/opsweave/verification/verifier.py`, applied **strictly as the global
   `min_top_score` floor** in `src/opsweave/agents/workflow.py` when
   `sufficiency_policy["min_top_score"]` is omitted (`None`) and `ranked[0]["model_id"]`
   starts with `"M5C_tri_blend_oof_v2"`.
3. Explicit caller values in `sufficiency_policy["min_top_score"]` always take precedence.

## Rule Comparison (`p_tri_v2`, `M19b`, `360` Faulty + `360` Placebo)

| Gate Rule | `min_top_score` | `quiet_thr` | `PL_RE2` (`270`) | `PL_RE3` (`90`) | `RE2` Ans (`Acc@1\|Ans`) | `RE3` Ans (`Acc@1\|Ans`) |
|---|---:|---:|---:|---:|---:|---:|
| **Rule A (dual — adopted)** | **`0.4693`** | **`0.746517`** | **`1.11%`** | **`3.33%`** | **`88.15%` (`98.32%`)** | **`40.00%` (`91.67%`)** |
| Rule B (quiet-only — rejected) | `0.3500` | `0.4693` | `6.67%` | `13.33%` | `93.33%` (`96.83%`) | `66.67%` (`83.33%`) |
| Rule C (unified — rejected) | `0.4693` | `0.4693` | `5.56%` | `11.11%` | `93.33%` (`96.83%`) | `56.67%` (`92.16%`) |

## Consequences

- Zero weakening of quiet-window protection (`0.746517` stays intact).
- API schemas (`min_top_score: float = 0.35`) remain unchanged for backward compatibility.
- Note: `M18b` report rows correspond to **Rule A** (dual gate: `min_top_score=thr`,
  `quiet_calibrated_min_top_score=0.746517`).
