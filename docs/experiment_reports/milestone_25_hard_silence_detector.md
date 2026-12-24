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

Output JSON: `experiments/evaluation/m25_hard_silence_v1/results.json` (protocol committed at `f485d3d`).

### Policy `S1` (rank-1 override) vs unchanged `M5E_v3`

| Dataset | n | `M5E_v3` Acc@1 | `S1` Acc@1 | Change [95% CI] | Triggers (prec.) |
|---|---:|---:|---:|---|---|
| `RE2` | 270 | `0.9333` | `0.9333` | `0.0000` [0.0000, 0.0000] | `0/270` (`—`) |
| `RE3` | 90 | `0.8222` | `0.8222` | `0.0000` [0.0000, 0.0000] | `8/90` (**`1.0000`**) |
| `OpenRCA 2.0` (all) | 437 | `0.4966` | **`0.5812`** | **`+0.0847`** [0.0549, 0.1167] | `58/437` (`0.7759`) |
| `OpenRCA 2.0` `PodFailure` | 102 | `0.0294` | **`0.4706`** | **`+0.4412`** [0.3431, 0.5392] (`45` right, `0` wrong) | — |
| `OpenRCA 2.0` non-`PodFailure` | 335 | `0.6388` | `0.6149` | **`-0.0239`** [-0.0418, -0.0090] (`0` right, `8` wrong) | — |
| `Nezha` | 101 | `0.3267` | `0.3267` | `0.0000` [0.0000, 0.0000] | `1/101` (`0.0000`) |

Per-system `OpenRCA 2.0` (`M5E_v3` -> `S1`):
- `ORCA2-HS` (`136`): `0.3750 -> 0.6838` (`+0.3088` [0.2279, 0.3897], `43` right, `1` wrong)
- `ORCA2-OTEL` (`32`): `0.4688 -> 0.5000` (`+0.0312` [-0.0625, 0.1250], `2` right, `1` wrong)
- `ORCA2-TT` (`269`): `0.5613 -> 0.5390` (`-0.0223` [-0.0409, -0.0074], `0` right, `6` wrong)

### Healthy-window trigger rates

| Healthy set | n | Triggers | Rate [95% CI] |
|---|---:|---:|---|
| `re2_healthy` | 270 | `0` | **`0.0000`** [0.0000, 0.0140] |
| `re3_healthy` | 90 | `0` | **`0.0000`** [0.0000, 0.0409] |
| `orca_healthy` (2.5-min base) | 437 | `10` | **`0.0229`** [0.0125, 0.0416] |

### Promotion decision

| Rule | Result | Detail |
|---|---|---|
| 1. `OpenRCA 2.0` gain `>= +0.05` (CI excludes 0) | **PASS** | `+0.0847` [0.0549, 0.1167] |
| 2. `PodFailure` gain `>= +0.30` | **PASS** | `+0.4412` (`45` right, `0` wrong) |
| 3. Collateral regression `>= -0.01` on all slices | **FAIL** | Non-`PodFailure` `OpenRCA 2.0` dropped `-0.0239` (`8` wrong, `6` in `ORCA2-TT`) |
| 4. Healthy trigger rate `<= 0.02` on all healthy sets | **FAIL** | `re2_healthy` `0.0000`, `re3_healthy` `0.0000`, `orca_healthy` `0.0229` (`10/437`) |

**`S1` is NOT promoted and `S2` is NOT enabled.** `artifacts/m5_prod_v3/` and ranking order remain unchanged. Parameters are NOT re-tuned on these results. Key takeaway for a future pre-committed experiment: the physics-based disappearance signature gave `8/8` (`100%`) precision on `RE3`, `45/45` net gain on `PodFailure`, and `0/360` false triggers across `RE2`/`RE3` healthy windows — its only misses came from the `2.5-min`-baseline `orca_healthy` set (`10/437`) and `8` cascading/non-`PodFailure` `OpenRCA 2.0` cases (`6` in `ORCA2-TT`).

## Commands

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_m25_hard_silence.py
```
