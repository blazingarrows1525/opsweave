# Milestone 35: Zero-Leakage Calibration of `opsweave diff`, `opsweave verify`, and Symptom Memory

Output JSON: `experiments/evaluation/m35_evidence_gate_calibration_v1/results.json`.
Script: `scripts/calibrate_m35_evidence_gate.py`.

## Calibration Discipline

- Fitted **strictly on `RE2` healthy placebo windows (`n = 270`)** — zero tuning on `RE3` (`90` healthy + `90` fault), `OpenRCA 2.0` (`437` healthy + `437` fault), or `Nezha` (`101` fault).
- **Unit honesty:** Cached RCAEval/ORCA2/Nezha parquets store `log_err_rate_delta` as errors/second (unbounded), whereas `opsweave diff` computes fractional error-rate delta in `[-1, 1]`. Therefore `log_err_delta_threshold` is **NOT** calibrated from parquet (`0.05` remains a heuristic).
- Active volume floor for log JSD and trace ratios: `>= 30` baseline docs/spans and `>= 30` target docs/spans.

## 1. `opsweave diff` Thresholds & Measured Performance

| Mode / Policy | `RE2` healthy FA (`270`, cal) | `RE3` healthy FA (`90`, ZS) | `ORCA2` healthy FA (`437`, `2.5-min`) | `RE2` recall (`270`) | `RE3` recall (`90`) | `ORCA2` recall (`437`) | `Nezha` recall (`101`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `m31_uncalibrated_or` (old defaults) | `0.189` | `0.289` | `0.950` | `0.956` | `0.844` | `0.998` | `1.000` |
| `m35_re2_alpha05_or` | `0.137` | `0.222` | `0.929` | `0.933` | `0.789` | `0.991` | `1.000` |
| **`balanced` (default, Bonferroni `alpha=0.0125`, `1-of-N` + silence)** | **`0.030`** | **`0.067`** | `0.714` | **`0.826`** | `0.489` | **`0.979`** | **`0.743`** |
| `m35_re2_bonferroni_no_silence_or` | `0.030` | `0.067` | `0.709` | `0.826` | `0.489` | `0.979` | `0.743` |
| **`strict` (canary mode, `alpha=0.05`, `>=2` signals OR silence)** | **`0.004`** | **`0.033`** | **`0.195`** | `0.541` | `0.500` | **`0.924`** | **`0.752`** |

Shipped constants in `src/opsweave/diff/engine.py`:
- `balanced` (default): `exc=0.533333`, `jsd=0.599186`, `tr_ratio=2.346892`, `tr_err=0.05`.
- `strict` (`--mode strict`): `exc=0.4625`, `jsd=0.234113`, `tr_ratio=1.643122`, `tr_err=0.05`, `min_signals=2` (hard silence still fires).

Key trade-off: `balanced` cuts healthy false alarms by **-84% on `RE2`** and **-77% on held-out `RE3`**; `strict` cuts even `2.5-min` noisy `OpenRCA 2.0` healthy FA from **`95.0% -> 19.5%`**, at the cost of missing single-modality faults (`RE2` recall `0.826 -> 0.541`).

## 2. `opsweave verify` Adversarial Suite (`898` Real Fault Incidents)

Controlled templated drafts evaluated against ground-truth `DiffReport` facts across `RE2` + `RE3` + `ORCA2` + `Nezha` (`898` incidents, `67` hard-silent):
- Truthful hedged draft false-block rate: **`0.0` (`0/898`)**
- Exaggerated multiplier catch rate: **`1.0` (`898/898`)**
- Unhedged causal overclaim catch rate: **`1.0` (`898/898`)**
- Hard-silent blind-spot / omission catch rate: **`1.0` (`67/67`)**

Caveat: controlled templated drafts test deterministic verification precision/recall, not free-form human or LLM paraphrasing.

## 3. `opsweave memory` Cross-System Symptom Retrieval (`RE2` `LOSO`, `270` Cases, `6` Fault Classes)

- Before metric-family tokens: `same_fault_hit_at_1 = 0.1852`, `same_fault_hit_at_3 = 0.2556`.
- After adding metric-family tokens (`cpu`/`mem`/`load`/`latency`/`error`/`disk`/`network`/`workload`): `same_fault_hit_at_1 = 0.1889`, **`same_fault_hit_at_3 = 0.3000`** (`+4.44 pts`; uniform top-1 chance `0.1667`).
- `RE2 -> RE3` / `ORCA2` / `Nezha` exact-label overlap is `0` because fault taxonomies differ (`cpu/delay/disk/loss/mem/socket` vs `f1..f5` / ChaosMesh names).
