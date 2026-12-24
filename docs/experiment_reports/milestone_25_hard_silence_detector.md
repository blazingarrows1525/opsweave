# Milestone 25: Physics-grounded hard-silence detector (zero training)

## Protocol

Written and committed **before** running the detector on any benchmark or healthy window. Built directly from the Milestone 22 diagnosis: appending silence columns to the imbalanced supervised ranker failed (`0/82` on `ORCA2-HS` `PodFailure`) because `82/102` `PodFailure` cases live in the held-out `ORCA2-HS` fold, leaving only `20/571` (`3.5%`) in training.

### Fixed Hard-Silence Signature (no dataset fitting, zero threshold tuning)

For an incident with `trace_norm_spans` (`n_i`) and `trace_fault_spans` (`f_i`) per candidate service `i`:

1. Let `active = [j for j in incident if n_j >= 10]` and `r_med = median(f_j / n_j for j in active)`. Require `len(active) >= 2` and **`r_med >= 0.25`** (peers stayed alive; excludes cluster-wide collapses).
2. A service `i` is **hard-silent** if:
   - `n_i >= 50` (substantial baseline traffic),
   - `expected_i = n_i * r_med >= 20.0`, and
   - `f_i / expected_i <= 0.02` (`>= 98%` loss relative to peers).
3. **Uniqueness:** trigger **only when exactly `1` service** in the incident is hard-silent. If `0` or `>= 2` services match, do not trigger (cascading multi-service outages are not assigned a single disappearance culprit).

### Policies Evaluated Across All 4 Datasets (unchanged `M5E_v3` & gates)

- **S1 (rank-1 override):** when exactly 1 service triggers, move it to rank #1 (keeping all other services in `M5E_v3` order). Evaluated on:
  - `OpenRCA 2.0` (`437` faulty + `437` healthy, broken down by `PodFailure` / non-`PodFailure` and system)
  - `RE2` (`270` faulty + `270` healthy, using stored `M5E_v3` OOF scores)
  - `RE3` (`90` faulty + `90` healthy, using stored `M5E_v3` zero-shot scores)
  - `Nezha` (`101` faulty, using `M5E_v3` features from M24; healthy FA stays `NOT_MEASURED` at scale)
- **S2 (advisory warning only):** same trigger, no ranking or status mutation.

### Pre-Committed Promotion Rules for S1

Promote `S1` as a ranking override **only if all four hold**:

1. **OpenRCA 2.0 overall gain:** Acc@1 rises by at least `+0.05` vs `M5E_v3` (`0.4966`), and the 95% paired bootstrap CI (10,000 resamples, seed `42`) excludes `0`.
2. **`PodFailure` gain:** Acc@1 on `PodFailure` (`n=102`) rises by at least `+0.30`.
3. **No collateral regression:** Acc@1 drops by at most `0.01` on each of non-`PodFailure` OpenRCA 2.0 (`335`), `RE2` (`270`), `RE3` (`90`), and `Nezha` (`101`).
4. **Healthy false-trigger cap:** hard-silence trigger rate is **`<= 0.02`** on each of `re2_healthy` (`270`), `re3_healthy` (`90`), and `orca_healthy` (`437`).

Note: `S2` (advisory warning) may still be reported as a non-mutating diagnostic signal only if Rule 4 passes (`<= 0.02` trigger rate on all healthy sets).

## Results

_Pending evaluation._
