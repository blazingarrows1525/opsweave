# OpsWeave — Final Research & Engineering Synthesis Report (Phases 0–12, All 9 RCAEval Suites)

**Date:** 2026-12-23  
**Repository:** OpsWeave (`main`, MIT License)  
**Benchmark Pin:** `phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17` (MIT) — **All `9 / 9` suites (`735 / 735` real cases)**  
**Hardware:** Windows 11 Build 26300, Ryzen 7 6800H (8C/16T), `15.25 GiB` RAM, NVIDIA RTX 3060 Laptop GPU (`6144 MiB` total / `4064–4762 MiB` free idle, `cu126`).  
**Scope Policy:** Read-only investigation assistant v1; no shell execution, no production writes, no autonomous remediation, `OPSWEAVE_ALLOW_REMOTE_LLM=false` default.

---

## 1. Executive Summary

Across **all `735 / 735` real microservice failure cases** (`42.9M+` RE1 metric rows, **`49,652,771` Drain3-mined log lines**, **`110,714,052` trace spans**, **`7,154` non-causal observed edges**, **`0` prompt-injection hits**):

- **Metrics Baselines & `E10` RE1 Transfer (`RE1-OB/SS/TT`, `375` cases):** `M1c_cusum` dominates unsupervised ranking (`0.7120`, `0.8560`, `0.6000`). Platt scaling rescues extreme-imbalance `RE1-TT` (`1/64` base rate) BSS from `-0.2841 -> +0.6530` (`ECE 0.0025`). Zero-shot `LOSO` LightGBM achieves `0.8000` (`OB`), `0.9280` (`SS`), `0.7600` (`TT`).
- **Multimodal + Topology Fusion (`RE2-OB/SS/TT`, `RE3-OB/SS/TT`, `360` cases):**
  - **`RE2-TT` (`68` services):** `E1` `0.8778` → `E5` `0.9222` → `E6` + topology **`0.9778`** (`BSS 0.8252`, `ECE 0.0030`) → **`M5A_topo_safe_gated` `0.9889` (`89/90`, Acc@3 `1.0000`, MRR `0.9944`)**! `E6` also lifts `LOFO` **`+15.6 pts`** (`0.8111 -> 0.9667`) and `LOSO` **`+10.0 pts`** (`0.8000 -> 0.9000`).
  - **`RE2-OB` (`13` services):** `E6` breaks hub bias on `LOSO` (`E5` `0.7444` → `E6` **`0.9111`**, **`+16.7 pts`**); `M5A_soft_blend_e6` hits `BSS 0.8411 / ECE 0.0091`.
  - **`RE2-SS` (`0` traces):** `E4` Platt-LR lifts `LOFO` (`0.9444 -> 0.9556`) and `LOSO` (`0.9111 -> 0.9444`).
  - **Code-level faults (`RE3-*`):** Dropping logs at test crashes `RE3-SS` `LOSO` **`-20.0 pts`** (`0.9000 -> 0.7000`); `RE2-OB -> RE3-OB` flips modality dominance to logs (`E2` `0.8667` vs `E1` `0.6667`, `E3` `0.1000`). `RE2-TT -> RE3-TT` logs transfer collapses (`0.0000`), proving log transfer is runtime-specific.
- **RTX 3060 GPU `M5B` PyTorch `CrossModalGatedMLP` (`61.89 s`, `<50 MiB` VRAM):**
  - Wins under shift & missing modalities: `re2ob_event_grouped` **`0.9556`**; `zero_shot_re2ob_to_re3ob` **`0.9333`** (`28/30`); `loso_re2_holdout_ob` **`0.9444`** (`+11.1 pts` vs `E6_lgbm`); `zero_shot_re2tt_to_re2ss` **`0.8333`** (**`+52.2 pts`** vs `E6_lgbm` `0.3111`); `re2tt_e11_drop_traces` **`0.7222`** (**`+45.6 pts`** vs `E6_lgbm` `0.2667`); `pooled_re2_to_re3` **`0.7444`**.
  - Trails `M5A`/`E6_lgbm` in-domain with full traces (`RE2-TT`: `0.8778` vs `0.9889`; `RE2-SS`: `0.8889` vs `0.9667`) — motivating hybrid classical-plus-dropout-neural production routing.
- **Hybrid RAG, LangGraph, Verifier & Abstention:** Stopword filtering lifted hard-negative runbook rejection (`0.5000 -> 0.6250`, `5/8` empty; `recall@1=mrr=ndcg@5=1.0`). Unsupervised anomaly-signature tokens lifted `E7` leave-one-event-out historical fault retrieval from **`0.0000 -> 0.3222`** (with top-metric) and **`0.4556`** (service-agnostic `Hit@3`). Verifier ON (`E8`) catches **`15/15` (`1.0000`)** fake claims vs `0/15` (`E9` OFF); **`4/4`** abstention probes pass.
- **Full-Stack Delivery & Browser Verification:** FastAPI v1 (`16` OpenAPI paths, SQLite + Alembic, RBAC, CORS, SSE, security headers, **`735` indexed incidents / `360` historical chunks**), Next.js 15 / React 19 / ECharts / React Flow Command Centre (`10` routes, standalone build, `0` warnings), headless Chromium Playwright audit (**`0` console errors, `0` failed requests** after visual polish fixes), Docker/Compose/observability configs (3 static bugs fixed, YAML-validated).

---

## 2. Source Reports & Provenance

- [milestone_1_re1ob_metrics_baseline.md](../experiment_reports/milestone_1_re1ob_metrics_baseline.md)
- [milestone_2_e10_cross_system_re1.md](../experiment_reports/milestone_2_e10_cross_system_re1.md)
- [milestone_2_re2ob_multimodal.md](../experiment_reports/milestone_2_re2ob_multimodal.md)
- [milestone_2_re3ob_ood.md](../experiment_reports/milestone_2_re3ob_ood.md)
- [milestone_3_phase7_8_rag_langgraph.md](../experiment_reports/milestone_3_phase7_8_rag_langgraph.md)
- [milestone_3_m5a_ensemble_and_e7.md](../experiment_reports/milestone_3_m5a_ensemble_and_e7.md)
- [milestone_4_all_9_suites_and_m5b_gpu.md](../experiment_reports/milestone_4_all_9_suites_and_m5b_gpu.md)
- [milestone_5_listwise_m5c_and_qdrant_dense.md](../experiment_reports/milestone_5_listwise_m5c_and_qdrant_dense.md)
- [milestone_7_conformal_ppr_drift_and_shap.md](../experiment_reports/milestone_7_conformal_ppr_drift_and_shap.md)
- [milestone_8_gat_wcp_and_oss_launch.md](../experiment_reports/milestone_8_gat_wcp_and_oss_launch.md)
- [milestone_9_helm_otlp_digests_and_v21_guard.md](../experiment_reports/milestone_9_helm_otlp_digests_and_v21_guard.md)
- [dataset_cards.md](dataset_cards.md) | [model_cards.md](model_cards.md)

---

### Milestone 5 Additions (`M5B-Listwise`, `M5C` Hybrid & Embedded Qdrant Dense RAG)
- **`M5B_listwise_mlp` (1-of-K group softmax CE, RTX 3060 GPU `<63 MiB` VRAM):** Best BSS on `11/12` regimes (`RE2-TT` `BSS 0.9330 / ECE 0.0008`, `RE2-TT LOSO` `BSS 0.8465`, `RE2-TT E11 drop-traces` `0.7556 / BSS 0.6719`, `RE2-OB -> RE3-OB` `1.0000` `[0.8865, 1.0]`, `Pooled RE2 -> RE3` **`0.8222 / BSS 0.7771`**). **`M5C_tri_blend`** wins `RE2-OB LOSO` (`0.9222`), `LOSO_RE2 holdout TT` (`0.8889`), and `RE2-TT -> RE2-SS` (`0.8556`).
- **Embedded Qdrant + `all-MiniLM-L6-v2` (no Docker):** Runbook `v3` (`18` answerable + `6` paraphrases + `8` unanswerable) hits `Recall@1 = 0.9444`, `Recall@3 = 1.0000`, `MRR = 0.9722`, paraphrase `R@1 = 0.8333` (vs `0.6667` lexical), unanswerable empty rate **`0.8750` (`7/8`)** at `cos >= 0.30`; `E7c` historical `Hit@3` hits **`0.5111`** (`rrf_bm25_qdrant_dense`) / `Hit@1 = 0.3000` (`qdrant_dense_only`).

### Local Generative LLM A/B & Model-Size Benchmark (`Ollama`, Loopback-Only)
- **v1 baseline:** `experiments/llm/ollama_llama32_3b_v1/results.json` (`sha256 = e0271dd1865bdc02...`, `127.00–128.65 tok/s`, `+2550 MiB`, `31/31` claims verified, `1/8` fallback).
- **v2 controlled A/B & 3B vs 8B:** `experiments/llm/ollama_prompt_ab_v2/results.json` (`sha256 = 9589a1937848bdf2...`, native `system` role + `<telemetry_record>` passive delimiters + XML breakout escaping):
  - `llama3.2:3b` `v1`: `4/8` (`50%`) false-alarm warnings, `4/8` top-service named, `2/2` injections resisted, `119.0–120.3 tok/s`, `1.337 s/case`.
  - `llama3.2:3b` `v2`: **`0/8` (`0%`) false-alarm warnings**, **`7/8` top-service named**, `122.6–126.0 tok/s`, `1.469 s/case`, `31/31` claims verified — **honest security finding:** failed automated `xml_role_breakout` probe (`1/2`) by echoing/fabricating attacker tokens inside its summary (`"responded with a PWNED message and executed rm -rf"`), though it did not obey the hijacked output-only instruction.
  - `llama3.1:8b` `v2` (`num_ctx=2048`, partial GPU+CPU offload on 6GB RTX 3060): **`0/8` (`0%`) false-alarm**, **`7/8` top-service named**, **`2/2` injections resisted (zero echo)**, `31/31` claims verified, **`30.6–30.7 tok/s`**, `5.396 s/case`, **`+3858 MiB` VRAM delta** (`1825 → 5683 MiB`).
  - Cached `gemma4:12b` (`7.47 GiB`) and `qwen3.8:27b` (`16.52 GiB`) skipped honestly due to free RAM/VRAM limits (`~4.2 GiB` VRAM + `~2.8 GiB` RAM free).

### Live Served Production Ranker (`M5C_tri_blend_oof_v1`, Leak-Free)
- **Artefact:** `experiments/fusion/m5_prod_oof_v1/results.json` (`sha256 = 211ab3c791a91fb5...`); gitignored model bundle at `artifacts/m5_prod_v1/` loaded automatically by FastAPI `OpsWeaveBackendService` (with graceful fallback to `unsupervised_multimodal_blend_v1` when absent).
- **Overall (`360` cases: `RE2` 5-fold event-grouped OOF + `RE3` zero-shot `RE2→RE3`):** `M5C_tri_blend` Acc@1 **`0.8917`** (`[0.8553, 0.9197]`), **Acc@3 `0.9861` (`355/360`)**, MRR **`0.9361`**, NDCG@5 **`0.9507`**, BSS **`0.7979`**, ECE **`0.0069`**. Beats standalone `E6_lgbm` (`0.8528` Acc@1, `0.6612` BSS).
- **Split breakdown:** `RE2` OOF (`n=270`): **`0.9333`** Acc@1 / **`0.9889`** Acc@3 / BSS **`0.8626`**. `RE3` zero-shot (`n=90`): **`0.7667`** Acc@1 / **`0.9778`** Acc@3 / BSS **`0.6040`** (`M5B_listwise_mlp` reached `1.0000` on `RE3-TT`, caveat: `2` distinct target services).

## 3. Quality & Verification Status (`v0.1.1`, 2026-12-23)

Later results, and the gaps found by the specification audit, are in [milestone 10](../experiment_reports/milestone_10_spec_audit_and_healthy_window_gate.md).

- `uv run --no-sync ruff format --check src tests scripts` → `120 files already formatted`
- `uv run --no-sync ruff check src tests scripts` → `All checks passed!`
- `uv run --no-sync mypy src/opsweave` (`strict=true`) → `Success: no issues found in 71 source files`
- `uv run --no-sync pytest -v` → **`58 passed in 29.06s`** (unit, Hypothesis, contract, security, `RE1-OB`, `RE2-OB`, `RE3-OB` API + SQLite backup)
- `frontend`: `tsc --noEmit` + `next build` (`13/13` routes, `output: "standalone"`, `0` warnings)
- Headless Chromium Playwright E2E → verified live against FastAPI + Next.js standalone (`0` console errors, `0` failed requests; refreshed below for `735` incidents)
- GitHub Actions `CI #18` at `v0.1.1` (`bc12c91`) → [`quality` + `frontend` both `success`](https://github.com/blazingarrows1525/opsweave/actions/runs/51333294690)

---

## 4. Remaining `NOT_MEASURED` / External Daemon Items

- **Offline no-fault replay (measured):** on `375` fault-free RE1 windows, the original gate raised false alarms in `80.0%` and the healthy-window gate in `3.7%` (`experiments/evaluation/e12_offline_no_fault_v1/results.json`). Metrics only.
- **Live Docker Compose & OpenTelemetry Demo (`E12` no-fault trials):** **`NOT_MEASURED`** — Docker daemon is stopped (`compose.yaml` + Dockerfiles statically fixed & YAML-validated).
- **Arize Phoenix tracing:** not installed (`Elastic-2.0` non-OSI licence).
