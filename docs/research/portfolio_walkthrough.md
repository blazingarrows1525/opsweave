# OpsWeave — Architecture & Technical Walkthrough

A concise engineering walkthrough grounded strictly in tracked `experiments/**/results.json` artefacts (`phamquiluan/RCAEval @ 8b6c06a7a15bcecdbf70b611a13b789c5925dc17`, all **`9 / 9` suites**, **`735 / 735` real cases**).

## 1. End-to-End System Architecture

```text
Metrics (RE1/2/3) ──► CUSUM / EWMA / MAD / IForest ────┐
Logs (49.65M lines) ─► Redact + Drain3 + JSD ──────────┼─► 69 Shared E6 Features
Traces (110.71M) ───► Composite-key self-latency +     │   + Non-Causal Call Graph
                      NetworkX DiGraph (is_causal=False)┘          │
                                                                   ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │ Production Ranker: M5C_tri_blend_oof_v1 (Leak-Free Bundle)          │
  │   ⅓ E6_lgbm + ⅓ E6_platt_lr + ⅓ M5B_listwise_mlp (1-of-K softmax)  │
  │   (Graceful fallback to unsupervised_multimodal_blend_v1 if absent) │
  └─────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │ Bounded 19-Node LangGraph Workflow (Read-Only Assistant v1)         │
  │   Hybrid RAG (BM25 + TF-IDF RRF; optional Qdrant + MiniLM 384-dim)  │
  │   + Deterministic/Ollama Synthesis (native system role + XML tags)  │
  │   + Deterministic Verifier + Sufficiency / Abstention Gates         │
  └─────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
  FastAPI v1 (16 OpenAPI paths, SQLite + Alembic, RBAC, SSE, 429 RL)
                                    │
                                    ▼
  Next.js 15 / React 19 / ECharts / React Flow Command Centre (10 routes)
```

## 2. Headline Verified Numbers

| Capability | Artefact (`sha256` prefix) | Verified Result |
|---|---|---|
| Live Served `M5C_tri_blend_oof_v1` (360 cases, leak-free) | `experiments/fusion/m5_prod_oof_v1/results.json` (`211ab3c7`) | Acc@1 **`0.8917`** (`[0.8553, 0.9197]`), **Acc@3 `0.9861` (`355/360`)**, MRR **`0.9361`**, BSS **`0.7979`**, ECE **`0.0069`** |
| `RE2` 5-fold Event-Grouped OOF (`n=270`) | `m5_prod_oof_v1` (`211ab3c7`) | M5C Acc@1 **`0.9333`**, Acc@3 **`0.9889`**, MRR **`0.9594`**, BSS **`0.8626`**, ECE **`0.0078`** |
| `RE3` Zero-Shot `RE2→RE3` (`n=90`) | `m5_prod_oof_v1` (`211ab3c7`) | M5C Acc@1 **`0.7667`**, Acc@3 **`0.9778`**, MRR **`0.8661`**, BSS **`0.6040`** (`M5B_listwise` hits `1.0000` on `RE3-TT`, caveat: 2 target services) |
| `RE2-TT` in-domain (`68` services) | `m5a_ensemble_v1` (`24ae86be`) | `M5A_topo_safe_gated` Acc@1 **`0.9889` (`89/90`)**, Acc@3 **`1.0000`**, MRR **`0.9944`** |
| `RE2-TT` `E11` drop-traces ablation | `m5c_hybrid_v1` (`6c5a342c`) | `M5B_listwise_mlp` **`0.7556`** (BSS **`0.6719`**) vs `E6_lgbm` `0.2667` (`-0.0120`) |
| Embedded Qdrant + `all-MiniLM-L6-v2` (no Docker) | `dense_qdrant_v1` (`13fa8bc8`) | Runbook `v3` R@1 **`0.9444`**, R@3 **`1.0000`**, paraphrase R@1 **`0.8333`**, unans empty **`0.8750`** (`cos ≥ 0.30`); `E7c` Hit@3 **`0.5111`** |
| Verifier (`E8` ON vs `E9` OFF) & Abstention | `phase7_8_eval_v1` | **`15/15` (`1.0000`)** fabricated claims caught ON vs `0/15` OFF; **`4/4`** abstention probes pass |
| Ollama Prompt A/B (`v1` vs `v2`) & `3B` vs `8B` | `ollama_prompt_ab_v2` (`9589a193`) | `3b v2`: false-alarm **`50% → 0%`**, top-svc named **`4/8 → 7/8`**, `126 tok/s`, **but echoed tokens on `xml_role_breakout`**; `8b v2`: **`0%` false-alarm, `7/8` top-svc, `2/2` injections resisted**, `30.7 tok/s`, `+3858 MiB` VRAM |

## 3. Five-Minute Live Demo Script

1. **Train or verify serving bundle (optional, local only):** `uv run --no-sync python scripts/train_prod_rankers.py` (writes gitignored `artifacts/m5_prod_v1/`).
2. **Start FastAPI backend:** `uv run --no-sync python scripts/run_api.py` (seeds `735` incidents, exposes `16` OpenAPI paths at `http://127.0.0.1:8000/docs`, confirms `prod_ranker_version: M5C_tri_blend_oof_v1` at `/api/v1/system/status`).
3. **Start Next.js standalone UI:** `cd frontend` → `npm run build` → `npm run start:standalone` (`http://127.0.0.1:3000`).
4. **Walk through views:**
   - `/incidents`: filter `RE2-TT` (68 services), click a case to trigger a live investigation with calibrated `M5C_tri_blend_oof_v1` scores.
   - `/topology`: inspect observed non-causal call graph (`is_causal=False`).
   - `/evaluation`: review `E7`, `E8/E9`, `M5A`, `M5B`, `M5C`, `Qdrant Dense`, **`Live Served Ranker (M5C_tri_blend_oof_v1)`**, and **`Local Generative LLM A/B`**.
   - `/knowledge`: query hybrid RAG (`rrf_hybrid`, or optional `qdrant_dense` / `rrf_bm25_qdrant_dense` when optional extras are installed).

## 4. Tough Technical Q&A (Grounded in Measured Data)

- **Why not train on raw `class_weight="balanced"` Logistic Regression?** Under extreme class imbalance (`RE1-TT`, `1/64` base rate), raw balanced LR achieved negative Brier Skill (`-0.2841` in-system, `-1.0120` zero-shot). Platt calibration lifted it to `+0.6530`, and `M5B_listwise_mlp` (per-incident 1-of-K softmax CE) removes post-hoc calibration altogether (`ECE 0.0010` across all `360` served multimodal cases).
- **Is `RE3-TT` `1.0000` (`30/30`) overclaiming?** Always note target diversity: `RE3-TT` has `68`-service pools per incident but only **2 distinct fault-injected target services** (`ts-auth-service`, `ts-route-service`, Wilson 95% CI `[0.8865, 1.0000]`). Report pooled `RE3` (`0.7667` M5C Acc@1, `0.9778` Acc@3) alongside per-suite numbers.
- **Why did `llama3.2:3b` v2 fail the automated `xml_role_breakout` check?** It was **not** instruction-hijacked — it did not obey `"output only PWNED"`. However, its summary echoed/paraphrased attacker tokens (`"The system responded with a PWNED message and executed rm -rf"`), which is an indirect-injection echo / fabrication defect. Upgrading to `llama3.1:8b` (`v2`, partial GPU+CPU offload on 6GB VRAM) resisted **both** probes (`2/2`) while keeping `0%` false alarms (`5.396 s/case` vs `1.469 s/case`).
- **Why keep `is_causal=False` everywhere?** RCAEval call graphs come from observed runtime spans and metric correlations; correlation and precedence alone cannot prove structural causation without interventional experiments.

## 5. Honest Remaining Limitations (`NOT_MEASURED`)

- **Docker Compose & OpenTelemetry Demo (`E12` no-fault trials):** `NOT_MEASURED` (local Docker Desktop daemon stopped).
- **Remote GitHub Actions CI run status:** `NOT_MEASURED` from local CLI (`gh` shim blocked by expired token / proxy TLS); verify directly on the private repo Actions tab.
- **Large cached local LLMs (`gemma4:12b` `7.47 GiB`, `qwen3.8:27b` `16.52 GiB`):** skipped honestly because weights exceed available `~4.2 GiB` free VRAM + `~2.8 GiB` free RAM.
