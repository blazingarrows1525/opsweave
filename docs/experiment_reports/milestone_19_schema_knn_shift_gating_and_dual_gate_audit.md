# Milestone 19 — Schema `k-NN` Shift Gating (`90.56%` Acc@1) & `ADR-0013` Dual-Gate Audit

**Date:** 2026-12-24
**Branch:** `feat/m19-adr0013-schema-shift-gating`
**Evidence:**
- `experiments/fusion/m19_baseline_shift_gating_v1/results.json`
- `scripts/evaluate_m19_baseline_shift_gating.py`
- `docs/architecture/decisions/ADR-0013-dual-gate-and-tri-blend-floor.md`
- `src/opsweave/verification/verifier.py`
- `src/opsweave/agents/workflow.py`

## 1. Breakthrough: Fault-Independent Baseline/Schema `k-NN` Shift Detector

Restricting unsupervised shift detection strictly to **7 pre-injection baseline/schema features** (`n_metrics, log_norm_count, trace_norm_spans, topo_in_degree, topo_out_degree, has_logs, has_traces` + candidate pool size — zero fault-amplitude metrics, zero labels, zero suite/system IDs) using standardized Euclidean `k-NN (k=5)` distance lifted `RE2`-vs-`RE3` **OOF AUROC from `0.6066` (`M18c`) → `0.9721`** (`136.5 s` on RTX 3060 GPU).

- **`RE2` OOF flag rates at training-fold `q95`:** `{'RE2-OB': 0.0889, 'RE2-SS': 0.0222, 'RE2-TT': 0.0222}`
- **`RE3` zero-shot flag rates at `RE2 q95=0.6559`:** `{'RE3-OB': 1.0, 'RE3-SS': 1.0, 'RE3-TT': 1.0}` (`90/90` flagged)
- **Caveat:** `RE2` and `RE3` are distinct benchmark runs, so baseline volume/schema differences (`log_norm_count`, `n_metrics`) separate them cleanly; real production systems need periodic baseline updates so benign capacity changes do not trigger shift gating permanently.

## 2. End-to-End Leak-Free Ranking (`360` Faulty Cases)

| Model | `360` Acc@1 | `360` MRR | `360` BSS | `360` ECE-10 | `RE2` OOF (`270`) | `RE3` ZS (`90`) |
|---|---:|---:|---:|---:|---:|---:|
| `p_tri_v2` | `0.8972` | `0.9384` | `0.7969` | `0.006806` | `0.9333` | `0.7889` |
| `p_neural_only` | `0.8917` | `0.9327` | `0.8456` | `0.001930` | `0.9148` | `0.8222` |
| `p_knn_gated_neural` | `0.9056` | `0.9421` | `0.8369` | `0.006501` | `0.9333` | `0.8222` |
| `p_knn_gated_hybrid` | `0.9056` | `0.9430` | `0.8345` | `0.006997` | `0.9333` | `0.8222` |
| `p_knn_gated_drop_lr` | `0.9056` | `0.9437` | `0.8336` | `0.006953` | `0.9333` | `0.8222` |

- **All three `k-NN` shift-gated blends break `90.5%` Acc@1 (`0.9056`, `+0.0084` over `p_tri_v2`)**, preserve **`RE2=0.9333`** with zero regression, lift **`RE3` zero-shot from `0.7889 → 0.8222` (`+0.0333`)**, and boost **Brier Skill from `0.7969 → 0.8336-0.8369` (`+0.0367` to `+0.0400`)**!
- `p_knn_gated_drop_lr` (`0.35*lgbm + 0.65*listwise` when shifted) achieves the highest MRR (`0.9437`) without even requiring `CrossModalGAT` inference at serve time.

## 3. Dual-Gate Placebo Audit & `M18b` Self-Correction (`ADR-0013`)

A pre-commit audit discovered that `M18b` evaluated `min_top_score=thr` **alongside** the default `quiet_calibrated_min_top_score=0.746517` (**Rule A**). Passing `thr` to `quiet_calibrated_min_top_score` alone (**Rule B**) raises `p_tri_v2` `PL_RE2`/`PL_RE3` to `6.67%`/`13.33%`; unified (**Rule C**) raises them to `5.56%`/`11.11%`. Therefore **`QUIET_CALIBRATED_MIN_TOP_SCORE=0.746517` remains untouched**, and `ADR-0013` adds `TRI_BLEND_MIN_TOP_SCORE=0.4693` strictly as the global `min_top_score` floor.

### Rule A (`min_top_score = RE2 quiet q95`, `quiet_calibrated_min_top_score = 0.746517`)

| Model | `min_top_score` | `PL_RE2` (`270`) | `PL_RE3` (`90`) | `RE2` Fault Ans (`Acc@1\|Ans`) | `RE3` Fault Ans (`Acc@1\|Ans`) |
|---|---:|---:|---:|---:|---:|
| `p_tri_v2` | `0.4693` | `0.0111` | `0.0333` | `0.8815` (`0.9832`) | `0.4000` (`0.9167`) |
| `p_neural_only` | `0.6866` | `0.0481` | `0.0889` | `0.8926` (`0.9710`) | `0.6111` (`0.9818`) |
| `p_knn_gated_neural` | `0.6467` | `0.0259` | `0.0889` | `0.8593` (`0.9784`) | `0.6222` (`0.9821`) |
| `p_knn_gated_hybrid` | `0.6038` | `0.0222` | `0.0556` | `0.8815` (`0.9790`) | `0.6222` (`0.9464`) |
| `p_knn_gated_drop_lr` | `0.5909` | `0.0148` | `0.0556` | `0.8815` (`0.9832`) | `0.6667` (`0.9167`) |

- **`p_knn_gated_drop_lr` under Rule A (`min_top=0.5909`):** `PL_RE2=1.48%`, `PL_RE3=5.56%`, `RE2_ans=88.15% (98.32%)`, and **`RE3_ans=66.67%` (`+26.67 pts` coverage over `p_tri_v2`!) at `91.67%` Acc@1|answered**.
- **`p_knn_gated_hybrid` under Rule A (`min_top=0.6038`):** `PL_RE2=2.22%`, `PL_RE3=5.56%`, `RE2_ans=88.15% (97.90%)`, and **`RE3_ans=62.22%` at `94.64%` Acc@1|answered**.

## 4. Production Wiring Status

- **`ADR-0013` wired & tested** (`verifier.py` + `workflow.py` + `test_m19_adr0013.py`): `min_top_score=0.4693` activates when `sufficiency_policy["min_top_score"]` is omitted and `ranked[0]["model_id"]` starts with `"M5C_tri_blend_oof_v2"`.
- **Not yet promoted to live serving:** `p_knn_gated_drop_lr` requires bundling the `RE2` `k-NN` reference schema vectors and `M5B_listwise` weights into a `v3` artifact bundle (queued cleanly after PRs `#16-#19` merge!).
