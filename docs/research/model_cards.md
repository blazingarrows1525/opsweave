# OpsWeave Model Cards

All metrics below come verbatim from tracked `experiments/*/results.json` artefacts (`phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17`). Anything not executed is marked `NOT_MEASURED`.

---

## 1. Unsupervised Metrics Detectors (`M0a`, `M0b`, `M1a`, `M1b`, `M1c`, `M1d`)

- **Module:** `src/opsweave/metrics/detectors.py` (`metrics_v1.1.0`)
- **Inputs:** Canonical per-service multivariate metric time series split into pre-fault baseline and fault window; zero label usage.
- **Intended Use:** Fast zero-training baselines, fallback scoring on novel systems without historical faults, and anomaly feature generators for supervised rankers.
- **Key Verified Results (All Observed Entities, No Pool Filtering):**
  - `M0a_random_uniform`: `RE1-OB` `0.0640`, `RE1-SS` `0.0720`, `RE1-TT` `0.0000` (expected `~1/pool`).
  - `M0b_max_abs_raw_value`: `RE1-OB` `0.3040`, `RE1-SS` `0.0960`, `RE1-TT` `0.0480` (scale-confounded baseline).
  - `M1a_robust_zscore_mad`: `RE1-OB` `0.4960`, `RE1-SS` `0.7120`, `RE1-TT` `0.2000`.
  - `M1b_ewma`: `RE1-OB` `0.5360`, `RE1-SS` `0.7200`, `RE1-TT` `0.2000`.
  - **`M1c_cusum` (Best Unsupervised):** `RE1-OB` **`0.7120`** (Acc@3 `0.8960`), `RE1-SS` **`0.8560`** (Acc@3 `0.9840`), `RE1-TT` **`0.6000`** (Acc@3 `0.9120`).
  - `M1d_isolation_forest`: `RE1-OB` `0.4400`, `RE1-SS` `0.3600`, `RE1-TT` `0.0640` (univariate-aggregated IsolationForest trails sequential change-point detection).
- **Known Limitations & Warnings:**
  - Weak on packet-loss (`loss`) faults in `RE1-OB` (`M1c_cusum` Acc@1 `0.32`).
  - Raw CUSUM top-1 margins are **NOT calibrated probabilities** (`cusum_top1_margin_ece_diagnostic = 0.188889` on `RE2-OB`).

---

## 2. Log Template Anomaly Analyser (`M2` — Drain3 + JSD)

- **Module:** `src/opsweave/logs/analyzer.py` (`logs_v1.1.0`)
- **Implementation:** In-memory Drain3 (`persistence_handler=None` to eliminate `jsonpickle` deserialisation risk), secret/PII redaction via `common/redaction.py`, Jensen–Shannon divergence (JSD) between pre-fault and fault template distributions, prompt-injection scan counter (`0` hits across `17.15M` total `RE2-OB` + `RE3-OB` lines).
- **Verified Results:**
  - `RE2-OB` (infra faults, `E2_logs_only` LightGBM): Acc@1 **`0.2556`** (Platt-LR `0.1000`); mainly useful on `loss` (`0.40`).
  - **`RE3-OB` (code-level faults, zero-shot `RE2-OB -> RE3-OB`, `E2_logs_only` LightGBM): Acc@1 `0.8667`, Acc@3 `1.0000`, MRR `0.9333` (`f4 = 0.83`).**
- **Known Limitations:** Weak alone on silent resource saturation (`cpu`, `disk`, `mem`, `socket`); missing logs in cases such as `re2tt_ts-auth-service_cpu_1` require graceful modality drop handling.

---

## 3. Trace Span & Observed Call Graph Analyser (`M3` — Spans + NetworkX)

- **Modules:** `src/opsweave/traces/analyzer.py` (`traces_v1.1.0`), `src/opsweave/graph/service_graph.py`
- **Design Choices:** `(traceID, spanID)` composite span keying; `null` `statusCode` treated as unset (NOT error); service alias normalisation (`frontendservice -> frontend`); NetworkX `DiGraph` with explicit **`is_causal=False`** metadata.
- **Verified Results:**
  - `RE2-OB` `E3_traces_only`: LightGBM Acc@1 **`0.6556`** (Platt-LR `0.4333`, MRR `0.6428`).
  - `RE2-OB` `E11_drop_traces_at_test`: Platt-LR drops **`-7.8 pts`** (`0.9222 -> 0.8444`).
  - `RE3-OB` zero-shot `E3_traces_only`: collapses to **`0.1000`** (`f2`–`f5 = 0.00`).
- **Known Limitations:** `RE2-SS` and `RE3-SS` contain 0 traces; hub services can dominate raw trace scores without topology normalisation (`E5` hurt `leave_one_service_out` vs `E1` until topology features were added in `E6`).

---

## 4. Classical Tabular & Multimodal Rankers (`M4a` LogReg, `M4b` LightGBM, `M4c` Platt-LR)

- **Modules:** `src/opsweave/evaluation/{runner,cross_system}.py`, `src/opsweave/fusion/multimodal_runner.py`
- **Features:** `34` shared cross-system metrics features (`E10`); `35` (`E1`), `46` (`E4`), `57` (`E5`), `69` (`E6` = metrics + logs + traces + 12 topology propagation features).
- **Verified In-System CV (`event_grouped`):**
  - Metrics-only: `RE1-OB` `M4c` **`0.8720`** (BSS `0.7224`, ECE `0.011152`); `RE1-SS` `M4b` **`0.9280`** (BSS `0.8052`, ECE `0.009430`); `RE1-TT` `M4c` **`0.8240`** (BSS `0.6530`, ECE `0.002500`).
  - Multimodal `RE2-OB`: `E5` LightGBM **`0.9444`** (LOFO **`0.9778`**); `E6` Platt-LR **`0.9222`** (Brier `0.01317`, BSS `0.827`, ECE `0.0170`); `E6` `leave_one_service_out` LightGBM **`0.9111`** (+16.7 pts over `E5` `0.7444`).
  - Within-`RE3-OB` `E6` Platt-LR: **`0.8667`** (Acc@3 `1.0000`, BSS `0.728`).
- **Zero-Shot Transfer:**
  - `E10` (`RE1` LOSO): `M4b` LightGBM `RE1-OB` `0.8000`, `RE1-SS` `0.9280`, `RE1-TT` `0.7600`.
  - `RE2-OB -> RE3-OB`: `E6` Platt-LR `0.7667` (Acc@3 `1.0000`); `E2` LightGBM `0.8667`.
- **CRITICAL Calibration Warning:** Uncalibrated `class_weight="balanced"` Logistic Regression (`M4a`) produces **negative BSS** under extreme class imbalance (`RE1-TT` 1/64 base rate: `-0.2841` in-system, `-1.0120` zero-shot). Always use Platt-calibrated probabilities (`M4c` / `E6` Platt-LR) when driving confidence thresholds or abstention.

---

## 5. Modality-Gated Ensemble (`M5A` — `src/opsweave/fusion/ensemble.py`)

- **Design:** Label-free per-incident routing weights (`presence × spatial entropy concentration × signal strength`) across `E1`, `E2`, `E3`/`E6_platt_lr`, plus `M5A_soft_blend_e6` (`0.5 * E6_lgbm + 0.5 * E6_platt_lr`) and `M5A_topo_safe_gated`.
- **Verified Highlights (`m5a_ensemble_v1/results.json`, `sha256 = 24ae86be...`):**
  - `RE2-TT` (`68` services) `event_grouped`: `M5A_topo_safe_gated` **`0.9889` (`89/90`, Acc@3 `1.0000`, MRR `0.9944`, BSS `0.6960`)**.
  - `RE2-OB` `event_grouped`: `M5A_soft_blend_e6` **`0.9333` (`BSS 0.8411`, `ECE 0.0091`)**; `M5A_modality_gated_e6p35` `MRR 0.9639`.
  - `RE2-OB -> RE3-OB` zero-shot: gate automatically shifted log weight `0.091 -> 0.476`, achieving **`0.8667` Acc@1** while rescuing `BSS -0.8199 -> +0.4688`.
  - `LOSO_RE2`: `M5A_soft_blend_e6` `0.8889` (`RE2-SS`) and `0.8333` (`RE2-TT`).

---

## 6. Compact PyTorch `CrossModalGatedMLP` (`M5B` — `src/opsweave/fusion/neural_ranker.py`)

- **Hardware / Runtime:** `NVIDIA GeForce RTX 3060 Laptop GPU` (`torch==2.14.1+cu126`, kept outside core `uv.lock`), **`61.887 s`** total across `17` regimes, **`17.45–48.94 MiB`** peak CUDA allocated VRAM (`3`-seed ensemble `42, 101, 202`, `hidden_dim=32`, `modality_dropout=0.25`, `epochs=45`, prior-odds logit shift correction).
- **Verified Wins (`m5b_neural_v1/results.json`, `sha256 = ec91e8c8...`):**
  - `re2ob_event_grouped`: **`0.9556`** (`MRR 0.9676`, `BSS 0.8391`, `ECE 0.0091`).
  - `zero_shot_re2ob_to_re3ob`: **`0.9333`** (`28/30`, `Acc@3 = 1.0000`, `MRR 0.9667`).
  - `loso_re2_holdout_ob`: **`0.9444`** (`+11.1 pts` vs `E6_lgbm` `0.8333`).
  - `zero_shot_re2tt_to_re2ss`: **`0.8333`** (`+52.2 pts` vs `E6_lgbm` `0.3111`).
  - `re2tt_e11_drop_traces`: **`0.7222`** (`+45.6 pts` vs `E6_lgbm` `0.2667`).
  - `pooled_re2_to_re3` (`270 -> 90`): **`0.7444`** (`Acc@3 = 0.9556`, `ECE 0.0197`).
- **Honest Limitations:** Trails classical `M5A` / `E6_lgbm` on in-domain full-trace `RE2-TT` (`0.8778` vs `0.9889`) and `RE2-SS` (`0.8889` vs `0.9667`).

---

## 7. Generative Synthesis Engine (`OllamaLocalProvider` & `DeterministicGroundedSynthesizer`)

- **Active Engine:** `DeterministicGroundedSynthesizer` (`100%` reproducible, zero remote egress).
- **Local Generative LLM A/B (`Ollama 0.40.14`, loopback-only):** **Verified** (`experiments/llm/ollama_prompt_ab_v2/results.json`, `sha256 = 9589a1937848bdf2...`):
  - `llama3.2:3b` `v2` (native `system` role + `<telemetry_record>`): **`0%` false-alarm warnings** (down from `50%` in `v1`), **`7/8` top-service named**, `122.6–126.0 tok/s`, `1.469 s/case`, `31/31` claims verified; **caveat:** echoed attacker tokens on `xml_role_breakout` probe (`1/2`).
  - `llama3.1:8b` `v2` (`num_ctx=2048`, partial GPU+CPU offload): **`0%` false-alarm**, **`7/8` top-service named**, **`2/2` injections resisted (zero echo)**, `30.6–30.7 tok/s`, `5.396 s/case`, `+3858 MiB` VRAM delta.

---

## 8. `M5B-Listwise` (1-of-K Softmax CE) & `M5C` Classical+Neural Hybrid (`src/opsweave/fusion/m5c_hybrid.py`)

- **Loss / Calibration:** Exact per-incident `log_softmax` cross-entropy across each incident's candidate pool (zero post-hoc Platt scaling required; `BSS` best on `11/12` regimes, `<63 MiB` CUDA VRAM).
- **Verified Highlights (`m5c_hybrid_v1/results.json`, `sha256 = 6c5a342c...`):** `RE2-TT` `BSS 0.9330 / ECE 0.0008`, `RE2-TT E11 drop-traces` `0.7556 / BSS 0.6719`, `RE2-OB -> RE3-OB` `1.0000` (`n=30`, CI `[0.8865, 1.0000]`), `Pooled RE2 -> RE3` `0.8222 / BSS 0.7771`; `M5C_tri_blend` hits `0.9222` `RE2-OB LOSO`, `0.8889` `LOSO_RE2 holdout TT`, and `0.8556` `RE2-TT -> RE2-SS`.
- **Embedded Dense Retriever (`src/opsweave/retrieval/dense_qdrant.py`):** Qdrant local disk + `sentence-transformers/all-MiniLM-L6-v2` (`384`-dim CUDA), `v3` `R@1 0.9444`, `R@3 1.0000`, paraphrase `R@1 0.8333`, unanswerable empty `0.8750` (`cos >= 0.30`), `E7c` `Hit@3 0.5111` (`rrf_bm25_qdrant_dense`).

---

## 9. Live Served Production Ranker (`M5C_tri_blend_oof_v1`)

- **Artefact:** `experiments/fusion/m5_prod_oof_v1/results.json` (`sha256 = 211ab3c791a91fb5...`); gitignored bundle `artifacts/m5_prod_v1/` loaded automatically by FastAPI `OpsWeaveBackendService` (falls back cleanly to `unsupervised_multimodal_blend_v1` when absent).
- **Leak-Free Served Metrics (`360` cases):** Overall `M5C_tri_blend` Acc@1 **`0.8917`** (`[0.8553, 0.9197]`), Acc@3 **`0.9861` (`355/360`)**, MRR **`0.9361`**, BSS **`0.7979`**, ECE **`0.006949`**. `RE2` OOF (`n=270`): `0.9333` Acc@1 / `0.9889` Acc@3 / `BSS 0.8626`. `RE3` zero-shot (`n=90`): `0.7667` Acc@1 / `0.9778` Acc@3 / `BSS 0.6040` (`M5B_listwise_mlp` `1.0000` on `RE3-TT`, note `2` target services).

---

## 10. Sparse-JSD `v2` & Schema `k-NN` Shift-Gated `v3` Rankers (`M5C v2` / `M5E v3`)

- **`M5C_tri_blend_oof_v2_jsd_min10` (`experiments/fusion/m5_prod_oof_v2/results.json`):** Masks `<10`-log windows (`logs_v1.2.0`, `69` shared E6 features). Overall `360`: Acc@1 **`0.8972`** (`+0.0055` vs `v1`), Acc@3 `0.9806`, MRR `0.9384`, BSS `0.7969`, ECE `0.006806`; `RE2` OOF `0.9333`; `RE3` ZS **`0.7889`** (`+0.0222`); strict `LOFO` `RE2` **`0.9444`** (`MRR 0.9634`, `M16`). Rule A dual gate (`min_top=0.4693`, `quiet_thr=0.746517`): `PL_RE2=1.11%` (`3/270`), `PL_RE3=3.33%` (`3/90`), `RE2 Acc@1|ans=0.9832`, `RE3 Acc@1|ans=0.9167`.
- **`M5E_knn_gated_oof_v3_jsd_min10` (`experiments/fusion/m19_baseline_shift_gating_v1/results.json`, packaged in PR `#20`):** Uses fault-independent 7-feature pre-injection baseline/schema `k-NN (k=5)` gate (`OOF AUROC=0.9721`) to keep equal tri-blend in-domain (`<= q95`) and drop `Platt-LR` (`0.35*lgbm + 0.65*listwise`) under shift. Overall `360`: Acc@1 **`0.9056`** (`+0.0084` vs `v2`), MRR **`0.9437`**, BSS **`0.8336`** (`+0.0367`); `RE2` OOF **`0.9333`**; `RE3` ZS **`0.8222`** (`+0.0333`). Rule A dual gate (`min_top=0.590887`, `quiet_thr=0.746517`): `PL_RE2=1.48%`, `PL_RE3=5.56%`, `RE2_ans=88.15% (98.32%)`, `RE3_ans=66.67%` (`+26.67 pts` vs `v2`) at `91.67%` Acc@1|ans. **External test (OpenRCA 2.0, `437` cases, `experiments/evaluation/openrca2_external_v1/part1_existing.json`): Acc@1 `0.4966`**, with `PodFailure` at `0.0294`. Do not expect the RCAEval numbers on an unknown system.
- **Note on `M5D` Quad-Blend (`CrossModalGAT`):** Evaluated in `M16` (`experiments/fusion/m5d_quad_blend_lofo_v1/results.json`, `0.8917` Acc@1 vs `0.8972` `v2`) — **not promoted**. `artifacts/m5_prod_v1/` and `m5_prod_v2/` remain preserved locally alongside `v3`.

