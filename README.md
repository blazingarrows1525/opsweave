# OpsWeave — Evidence-Gated Multimodal Incident Intelligence

[![CI](https://github.com/blazingarrows1525/opsweave/actions/workflows/ci.yml/badge.svg)](https://github.com/blazingarrows1525/opsweave/actions/workflows/ci.yml) ![RCAEval](https://img.shields.io/badge/RCAEval-9%2F9%20suites%20(735%20cases)-0ea5e9) ![License](https://img.shields.io/badge/license-MIT-34d399) [![Release](https://img.shields.io/github/v/release/blazingarrows1525/opsweave)](https://github.com/blazingarrows1525/opsweave/releases/latest) [![Live Demo](https://img.shields.io/badge/Live%20Demo-Vercel-000000?logo=vercel)](https://opsweave-one.vercel.app)

**OpsWeave is the Evidence Gate for deploys, incidents, and AI SRE agents.** Point it at read-only Prometheus/Loki/Tempo/Jaeger endpoints (or snapshot files) to gate rollouts (`opsweave diff`), catch wrong numbers and silent-crash blind spots in postmortems or LLM drafts (`opsweave verify`), audit telemetry hygiene (`opsweave doctor`), remember incidents by symptom in git (`opsweave remember` / `similar`), calibrate noise floors locally (`opsweave calibrate`), and plug into Claude Code / Cursor via a zero-dependency read-only MCP server (`opsweave mcp`).

Underneath, it remains an evidence-gated, reproducible root-cause investigation platform Evaluated across **all `9 / 9` RCAEval suites (`735 / 735` real failure cases, `49.65M` Drain3 log lines, `110.71M` trace spans, `7,154` non-causal call edges)**, it pairs calibrated classical/ML ensembles (`M5A`) and an RTX 3060 GPU `CrossModalGatedMLP` (`M5B`, `<50 MiB` VRAM) with hybrid RAG, claim-level verification, a bounded 19-node LangGraph workflow, FastAPI v1, and a Next.js 16 Command Centre UI.

> **Project status:** [`v0.5.0`](https://github.com/blazingarrows1525/opsweave/releases/latest) (`132 passed, 1 skipped` pytest, `88` strict mypy files, `24` OpenAPI paths, `96` SBOM components, `43` experiment `results.json` files, `51` RAG chunks; `0.6.0` not released yet; **all 5 CI jobs green** — `quality`, `frontend` w/ 3D Playwright+axe, `postgres-migrations` on PostgreSQL 17, `live-e2e` FastAPI+Next 16, and `deploy-checks` Helm+Docker+Trivy), with **`M5F_decoupled_lambdarank_v4_jsd_min10`** (`m5_prod_v4`, [milestone_28](docs/experiment_reports/milestone_28_decoupled_order_conf.md): `RE2` `0.9259`, `LOFO` `0.9407`, **`RE3` zero-shot `0.8556`**, `OpenRCA 2.0` `0.5080`, `Nezha` `0.3366`, healthy FA `3/270` `RE2` / `2/90` `RE3` / `31/437` `ORCA2`; supersedes `M5E_knn_gated_oof_v3_jsd_min10`) and a **3D machine-room frontend** live at [opsweave-one.vercel.app](https://opsweave-one.vercel.app). Phases `0–6` meet their gates; `7–12` are partial per the [specification audit](docs/experiment_reports/milestone_10_spec_audit_and_healthy_window_gate.md). Live local Docker Compose & OpenTelemetry Demo (`E12`) remain `NOT_MEASURED`. Reports: [milestone_16](docs/experiment_reports/milestone_16_quad_blend_lofo_and_rag_floor.md) | [milestone_18](docs/experiment_reports/milestone_18_dense_postmortems_gat_placebo_and_shift_gating.md) | [milestone_19](docs/experiment_reports/milestone_19_schema_knn_shift_gating_and_dual_gate_audit.md) | [milestone_20](docs/experiment_reports/milestone_20_m5_prod_v3_knn_gated_bundle.md) | [milestone_22](docs/experiment_reports/milestone_22_dead_service_visibility.md) | [milestone_23](docs/experiment_reports/milestone_23_upload_ranker_and_long_baselines.md) | [milestone_24](docs/experiment_reports/milestone_24_nezha_external_test.md) | [paper_draft.md](docs/research/paper_draft.md).

[![Start page: walk into a machine hall where something just broke](docs/images/start-page.jpg)](https://opsweave-one.vercel.app)

[![Command Centre: every service is a cabinet that opens to its evidence](docs/images/machine-room.jpg)](https://opsweave-one.vercel.app/command)

The halls, cabinets and headers are built from real, openly licensed data-centre photographs ([credits](frontend/public/photos/ATTRIBUTION.md)). How it works: [docs/architecture/frontend.md](docs/architecture/frontend.md).


## Quickstart — Daily Evidence Gate (Zero `torch`, Read-Only)

```bash
# 1. Deploy / canary / load-test gate (exit 0=PASS, 1=REGRESS, 2=WAIT)
opsweave diff --metrics before_after.csv --logs logs.jsonl --traces traces.csv --split-time 1730000240

# 2. Verify a postmortem, Slack draft, or AI summary against real telemetry
opsweave verify --draft postmortem.md --metrics before_after.csv --logs logs.jsonl --traces traces.csv --split-time 1730000240

# 3. Audit telemetry blind spots (short baselines, clock skew, silent-crash risk, secret leaks)
opsweave doctor --prom-url https://prom.internal --loki-url https://loki.internal --start 1730000000 --end 1730001200

# 4. Save & match incidents by symptom fingerprint in plain Markdown (zero vector DB)
opsweave remember --incident-id INC-412 --summary "Pool exhausted" --fix-ref "PR #412" --metrics inc.csv
opsweave similar --metrics new_inc.csv

# 5. Calibrate false-alarm thresholds on your own healthy windows (zero fault labels needed)
opsweave calibrate --healthy-metrics day1.csv day2.csv --out .opsweave/calibration.json

# 6. Connect Claude Code / Cursor via read-only stdio MCP (zero extra deps)
opsweave mcp
```

Architecture & GitHub Actions: [docs/architecture/evidence_gate_reshape.md](docs/architecture/evidence_gate_reshape.md), `.github/actions/opsweave-diff`, `.github/actions/opsweave-verify`.

## Headline Verified Results (`phamquiluan/RCAEval @ 8b6c06a7`, `735 / 735` Cases)

| Benchmark / Probe | Best Model / Setting | Verified Metric | Artefact |
|---|---|---|---|
| `RE1-OB` / `RE1-SS` / `RE1-TT` (`375` cases) | `M4c` Platt-LR / `M4b` LGBM | `0.8720` / `0.9280` / `0.8240` (`BSS 0.6530` vs `-0.2841` raw) | `experiments/metrics/re1*_m0_m1_v1/` |
| `RE2-OB` (`90` cases, multimodal) | `M5B` GPU / `E6` LOSO | `0.9556` (`BSS 0.8391`, `ECE 0.0091`); `LOSO` `0.9111` (`+16.7 pts`) | `experiments/fusion/m5b_neural_v1/` |
| `RE2-SS` (`90` cases, `0` traces) | `E1` LGBM / `E4` Platt-LR | `0.9667` (`event_grouped`); `LOSO` `0.9444` (`+3.3 pts` from logs) | `experiments/fusion/re2ss_full_v1/` |
| `RE2-TT` (`90` cases, `68` services!) | `M5A_topo_safe_gated` / `E6` | **`0.9889` (`89/90`, Acc@3 `1.0000`, MRR `0.9944`)**; `LOFO` `0.9667` | `experiments/fusion/m5a_ensemble_v1/` |
| `RE2-TT` `E11` drop-traces | `M5B` GPU (modality dropout) | **`0.7222`** vs `E6_lgbm` `0.2667` (**`+45.6 pts` rescue**) | `experiments/fusion/m5b_neural_v1/` |
| `RE2-OB → RE3-OB` code faults | `M5B` GPU / `M5A` gated | **`0.9333` (`28/30`)** / `0.8667` (`BSS +0.4688`) | `experiments/fusion/m5b_neural_v1/` |
| `LOSO_RE2` holdout OB / `RE2-TT → RE2-SS` | `M5B` GPU | **`0.9444`** (`+11.1 pts`) / **`0.8333`** (`+52.2 pts` vs `E6_lgbm`) | `experiments/fusion/m5b_neural_v1/` |
| `RE3-SS` `LOSO` (`30` code faults) | `E4` LGBM | `0.9000` (drop-logs crashes to `0.7000`, **`-20.0 pts`**) | `experiments/fusion/re3ss_v1/` |
| `E7` historical retrieval (LOGO, `n=90`) | Anomaly signature (`E7c`/`E7b`) | Fault Hit@3 **`0.4556`** / `0.3222` (vs `0.0000` service-only) | `experiments/retrieval/phase7_8_eval_v1/` |
| `E8` vs `E9` verifier + abstentions | Verifier ON vs OFF | **`15/15` (`1.0000`)** caught ON vs `0/15` OFF; `4/4` probes pass | `experiments/retrieval/phase7_8_eval_v1/` |
| `E12` offline false alarms (`375` fault-free windows, metrics only) | Healthy-window gate (`ADR-0010`) | **`3.7%`** (was `80.0%`); answers `40.0%` of real faults (was `49.1%`) at Acc@1 `0.9400` | `experiments/evaluation/e12_offline_no_fault_v1/` |
| `E12` offline multimodal (`360` fault-free `RE2`+`RE3` windows) | `ADR-0010` + `ADR-0011` (`p1 > 0.7465`) | Blend `60.3% → 3.3%`; zero-shot `RE3` `E6_lgbm` **`12.2% → 4.4%`** (LOSO `5.6%`, Acc@1 `0.9460`) | `experiments/evaluation/e12_offline_multimodal_no_fault_v1/` |
| Live Served `M5C_tri_blend_oof_v1` (`360` cases) | Leak-free OOF + `RE2→RE3` | Acc@1 **`0.8917`**, **Acc@3 `0.9861`**, MRR **`0.9361`**, BSS **`0.7979`**, ECE **`0.0069`** | `experiments/fusion/m5_prod_oof_v1/` |
| Qdrant + `all-MiniLM-L6-v2` Dense RAG (`v3`) | `qdrant_dense_cos030` | R@1 **`0.9444`**, R@3 **`1.0000`**, unans empty **`0.8750`**; `E7c` Hit@3 **`0.5111`** | `experiments/retrieval/dense_qdrant_v1/` |
| Local Ollama A/B (`v2`, loopback-only) | `llama3.1:8b` / `llama3.2:3b` | `0%` false-alarm (down from `50%`); `8b` resists **`2/2`** injections (`30.7 tok/s`) | `experiments/llm/ollama_prompt_ab_v2/` |

## Quick Start

### 10-Second Offline Demo (Zero Dataset Download)

```bash
uv sync --locked
uv run --no-sync opsweave demo
# Or bring your own CSV/JSONL/Parquet telemetry:
# uv run --no-sync opsweave investigate --metrics m.csv --logs l.jsonl --traces t.csv
```

### Backend API (`http://127.0.0.1:8000`)

```bash
uv sync --locked
uv run --no-sync pytest -v
uv run --no-sync python scripts/run_api.py
```

### Frontend UI (`http://127.0.0.1:3000`)

```bash
cd frontend
npm ci
npm run dev
# Standalone production build:
# npm run build && node .next/standalone/server.js
```

The start page is at `/`, the app at `/command`. Add `?3d=off` to an address for the still version, or `?3d=on` to force 3D.

## Optional GPU `M5B` Benchmark (`RTX 3060` / `cu126`)

```bash
uv pip install --index-url https://download.pytorch.org/whl/cu126 torch
uv run --no-sync python scripts/evaluate_m5b_neural.py
```

## Open-Source & Architecture Docs

- Onboarding (Graphify `905`-node index): [docs/architecture/onboarding_graphify.md](docs/architecture/onboarding_graphify.md)
- Contributing: [CONTRIBUTING.md](CONTRIBUTING.md) | Security: [SECURITY.md](SECURITY.md) | CoC: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- CycloneDX 1.5 SBOM: `docs/security/sbom.cdx.json` (generated via `scripts/generate_sbom.py`)
- Alertmanager webhook: `POST /api/v1/webhooks/alertmanager` (`20` OpenAPI paths) | Exports: `markdown`/`json`/`slack`/`discord`/`pagerduty`
- Helm v2 chart (read-only hardened): `deploy/helm/opsweave/` | Changelog: [CHANGELOG.md](CHANGELOG.md) | OTLP/Prometheus CLI: `opsweave investigate-otlp`

## Licence

MIT ([LICENSE](LICENSE)). External datasets retain their original licences (RCAEval: MIT; LogHub: academic; OTel Demo: Apache-2.0).
