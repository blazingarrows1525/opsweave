# Milestone 20 — `m5_prod_v3` Serving Bundle (`M5E_knn_gated_oof_v3_jsd_min10`, `90.56%` Acc@1)

**Date:** 2026-12-24
**Branch:** `feat/m20-prod-v3-knn-gated-bundle`
**Evidence:**
- `experiments/fusion/m5_prod_oof_v3/results.json`
- `src/opsweave/fusion/shift_gate.py`
- `scripts/build_m5_prod_v3_bundle.py`
- `tests/unit/test_m20_shift_gate_and_v3_bundle.py`

## 1. Bundle Promotion & Invariants

Built `artifacts/m5_prod_v3/` (`M5E_knn_gated_oof_v3_jsd_min10`, gitignored local weights with SHA-256 checksums in `manifest.json`) while keeping `artifacts/m5_prod_v1/` and `artifacts/m5_prod_v2/` **completely untouched**. Runtime: `231.9 s` on local RTX 3060 (`69` shared E6 features, `min_jsd_window_count=10`, `logs_v1.2.0`).

- **Policy:** `in_domain` (`k-NN <= q95=0.6559`) uses equal tri-blend `(lgbm + platt_lr + listwise) / 3`; `shifted` (`k-NN > q95`) drops `platt_lr` (`0.35*lgbm + 0.65*listwise`). Zero `CrossModalGAT` overhead at serve time.
- **Shift detector (`SchemaKnnShiftGate`, `270` `RE2` reference incidents):** `OOF AUROC = 0.9721`, `re2_shifted_rate = 0.0444`, `re3_shifted_rate = 1.0000`.
- **Bundle selector (`OPSWEAVE_MODEL_BUNDLE=auto`):** checks `("m5_prod_v3", "m5_prod_v2", "m5_prod_v1")` in `service.py` and `attribution.py`. Explicit pinning (`m5_prod_v2`, `m5_prod_v1`) continues to work identically.

## 2. Head-to-Head vs `m5_prod_v2` (`p_tri_v2`)

| Split | Acc@1 (`v2` → `v3`) | Acc@3 (`v2` → `v3`) | MRR (`v2` → `v3`) | Brier Skill (`v2` → `v3`) | ECE-10 (`v2` → `v3`) |
|---|---:|---:|---:|---:|---:|
| Overall Served (`360`) | `0.8972` → **`0.9056`** | `0.9806` → `0.9778` | `0.9384` → **`0.9437`** | `0.7969` → **`0.8336`** | `0.006806` → `0.006953` |
| `RE2` 5-fold OOF (`270`) | `0.9333` → **`0.9333`** | `0.9889` → `0.9852` | `0.9594` → **`0.9589`** | `0.8621` → **`0.8674`** | `0.007702` → `0.007341` |
| `RE3` Zero-Shot (`90`) | `0.7889` → **`0.8222`** | `0.9556` → `0.9556` | `0.8754` → **`0.8981`** | `0.6013` → **`0.7324`** | `0.011424` → `0.006102` |
| `LOFO` `RE2` (`270`) | `0.9444` → **`0.9444`** | `0.9852` → `0.9852` | `0.9634` → **`0.9632`** | `0.8450` → **`0.8506`** | `0.009609` → `0.009122` |

## 3. Dual-Gate Rule A Placebo Calibration (`quiet_thr = 0.746517`)

| Bundle | `min_top_score` | `PL_RE2` (`270`) | `PL_RE3` (`90`) | `RE2` Fault Ans (`Acc@1\|Ans`) | `RE3` Fault Ans (`Acc@1\|Ans`) |
|---|---:|---:|---:|---:|---:|
| `p_tri_v2` (`m5_prod_v2`) | `0.4693` | `0.0111` (`3/270`) | `0.0333` (`3/90`) | `0.8815` (`0.9832`) | `0.4000` (`0.9167`) |
| **`p_knn_gated_v3` (`m5_prod_v3`)** | **`0.5909`** | **`0.0148` (`4/270`)** | `0.0556` (`5/90`) | **`0.8815` (`0.9832`)** | **`0.6667` (`0.9167`)** |

**Honest tradeoff:** On `RE3` healthy placebo windows, `v3` fires on `5/90` (`5.56%`, Wilson 95% CI `[0.024, 0.1235]`) vs `3/90` (`3.33%`) for `v2`, while lifting **`RE3` fault coverage `+26.67 pts` (`40.00% → 66.67%`)** at identical `91.67%` `Acc@1|answered` and raising `RE3` zero-shot Brier Skill by `+0.1311` (`0.6013 → 0.7324`).

## 4. Follow-Up Note

Once PR `#19` (`ADR-0013`) merges, add `"M5E_knn_gated_oof_v3"` → `0.590887` inside `recommended_min_top_score_for_model(...)` in `verifier.py`, update `docs/research/paper_draft.md` & `notebooks/modelling/02_fusion_conformal_and_gat_summary.ipynb`, and prepare **`v0.4.0`** release before the final 3D visual frontend polish pass.
