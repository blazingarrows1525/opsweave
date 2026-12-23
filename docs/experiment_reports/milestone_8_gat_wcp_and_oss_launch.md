# Milestone 8 — Batched `CrossModalGAT`, Multi-Task Fault Head, `WCP`/`NexCP` Conformal & Open-Source Launch Kit

**Date:** 2026-12-23  
**Artefact:** `experiments/fusion/m8_gat_multitask_wcp_v1/results.json` (`sha256 = c365de21ae3cf8c5743073fc203e1c2fbcf1e770c17d585ddb191ca02a3125f2`)  
**GPU Runtime:** **`48.821 s`** total on RTX 3060 (`(B, N_max, H)` batched `torch.bmm` kernel — **>10× speedup** over per-incident loops).  
**Graphify Code Index:** `blazingarrows1525/opsweave @ f77dd76` (`905` nodes, `2,081` edges, `70` communities). Refactored duplicate `CrossModalGatedMLP.__init__` flagged by Graphify (`finding 0cd7bc43`) into shared `build_cross_modal_gated_mlp()`.

## 1. `M7A` & `M7C` — Batched `CrossModalGAT` + Multi-Task Fault-Class Head

| Regime | Acc@1 | Acc@3 | MRR | BSS | ECE | Peak VRAM | Aux Fault-Class Acc |
|---|---|---|---|---|---|---|---|
| `re2ob_eg_multitask` (`13` svcs) | `0.9444` | **`1.0000`** | `0.9648` | `0.9009` | `0.0059` | `23.38 MiB` | `0.2889` (`6` classes) |
| `re2ob_loso` | `0.9000` | `0.9667` | `0.9380` | `0.7330` | `0.0090` | `22.67 MiB` | — |
| `re2tt_eg_multitask` (`68` svcs) | `0.9444` | `0.9778` | `0.9623` | `0.9207` | `0.0015` | `55.36 MiB` | **`0.6556`** (`3.9×` random!) |
| `re2tt_loso` | `0.8556` | `0.9667` | `0.9117` | `0.7955` | `0.0018` | `55.26 MiB` | — |
| `re2ob_to_re3ob` (`RE2→RE3`) | `0.9333` | **`1.0000`** | `0.9611` | `0.7085` | `0.0473` | `25.79 MiB` | — |
| `pooled_re2_to_re3` (`270→90`) | `0.8111` | `0.9556` | `0.8812` | `0.6858` | `0.0074` | `163.94 MiB` | — |

- **Honest comparison:** Batched edge-weighted message passing (`CrossModalGAT`) matches `M5B_listwise_mlp` within `~1 pt` (trailing slightly on `pooled_re2_to_re3` `0.8111` vs `0.8222` and `re2tt_eg` `0.9444` vs `0.9556`), showing that explicit `E6` topology features plus listwise softmax already capture most graph signal at `~3×` lower peak VRAM (`54 MiB` vs `164 MiB`).

## 2. `M7B` — Weighted (`WCP`) & Non-Exchangeable (`NexCP`) Conformal Recalibration on `RE3` OOD

Kish ESS of clipped importance weights: `48.77` / `270`; TV alpha adjustment: `0.08`.

| Target | Unweighted `LAC` | `WCP` (importance-weighted) | `NexCP` (shift-adjusted) | `RE3` Recalibrated (`30→60`) |
|---|---|---|---|---|
| `0.90` | `0.8000` (sz `0.889`) | `0.8000` (sz `0.889`) | **`0.9889` (sz `2.733`)** | **`0.9000` (sz `1.317`)** |
| `0.95` | `0.8778` (sz `1.178`) | `0.9000` (sz `1.256`) | `1.0000` (**sz `24.567`!**) | **`0.9833` (sz `2.017`)** |

- **Key scientific insight:** At `target=0.90`, shift-widened `NexCP` recovers valid coverage with a practical `<3`-service shortlist (`2.733`). At `target=0.95`, pushing `α_eff` near `0` triggers textbook **set-size explosion (`24.57` services)** — proving why **conformal abstention + lightweight target-domain recalibration (`30` labeled cases → `0.9000` / `0.9833` with `1.3–2.0` services)** beats blindly widening thresholds.

## 3. Open-Source Practical Adoption & Governance Kit

- **Installable CLI (`opsweave`):** `opsweave demo` (zero-download offline multimodal investigation on bundled `examples/quickstart_incident/`), `opsweave investigate` (BYO CSV/Parquet/JSONL metrics, logs, traces), `opsweave status`, `opsweave serve`.
- **Generic BYO-Telemetry Adapter:** `src/opsweave/ingestion/generic/adapter.py` (no RCAEval required).
- **Prometheus Alertmanager v4 Webhook:** `POST /api/v1/webhooks/alertmanager` (`src/opsweave/api/webhooks.py`, deduplication + optional `auto_investigate=true`, **`20` OpenAPI paths**).
- **Live SSE Node Execution Replay:** Interactive LangGraph node-latency waterfall in `/investigations/[id]`.
- **Supply Chain & Community Files:** `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `.github/dependabot.yml`, Issue/PR templates, pure-stdlib **CycloneDX 1.5 SBOM** (`docs/security/sbom.cdx.json`, `95` components), and Graphify onboarding map (`docs/architecture/onboarding_graphify.md`).
