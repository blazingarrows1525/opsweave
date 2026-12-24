# Changelog

All notable releases of **OpsWeave** are documented here.

## [Unreleased]

### Added — Evidence Gate Reshape (M31–M34, zero new core deps)
- **Live read-only telemetry connectors (`src/opsweave/connectors/`):** Prometheus/VictoriaMetrics, Loki, Tempo, and Jaeger `GET` clients with bearer-token env lookup, ANSI stripping, secret redaction, malformed-row accounting, and `opsweave connect-check` (`feat/m31-diff-live-mcp`).
- **`opsweave diff` & `.github/actions/opsweave-diff`:** before/after regression gate (`PASS=0`, `REGRESS=1`, `WAIT=2`) fusing metric exceedance, log error/JSD novelty, trace p95 ratio, cross-signal disagreement, and peer-relative hard-silence detection with SHA-256 evidence hashes (`feat/m31-diff-live-mcp`).
- **Pure-stdlib read-only stdio MCP server (`opsweave mcp`):** JSON-RPC 2.0 (`2024-11-05`) exposing `opsweave_diff_window`, `opsweave_check_silence`, `opsweave_investigate_snapshot`, `opsweave_verify_report`, `opsweave_doctor`, and `opsweave_find_similar`.
- **`opsweave verify` & `.github/actions/opsweave-verify`:** deterministic postmortem/Slack/AI-claim truth-gate catching numeric contradictions, unhedged causal overclaims, omitted or falsely-healthy silent services, signal disagreements, and short baselines (`feat/m32-verify-truth-gate`).
- **`opsweave doctor`:** observability blind-spot auditor checking baseline depth (`<600s`), cross-modality clock skew (`>60s`), missing span `statusCode`, silent-crash risk, noisy baseline metrics, scrape gaps, secret leaks, and log prompt injections (`feat/m33-doctor-auditor`).
- **Git-native symptom memory (`opsweave remember` / `similar`) & zero-`torch` local self-calibration (`opsweave calibrate`):** plain Markdown + YAML frontmatter incident fingerprints matched by IDF-weighted Jaccard symptom overlap (ignoring service names per `E7c`), plus conformal finite-sample healthy-window threshold calibration usable via `opsweave diff --calibration` (`feat/m34-reshape-memory-calibrate-ui`).
- **Read-only API parity & `/workbench` UI:** additive `POST /api/v1/diff`, `POST /api/v1/verify`, and `POST /api/v1/doctor` endpoints (`docs/api/openapi.json` now `27` paths), plus the interactive **`/workbench` (Evidence Gate)** frontend route and architecture doc `docs/architecture/evidence_gate_reshape.md`.

### Added — Evidence Gate page (M36)
- **`/workbench` shows what the real code says.** Its five tools (check a draft, compare a release, health check, past incidents, use it yourself) read results that `scripts/export_workbench_demo.py` works out with the product's own code, instead of numbers typed into the page. With a connected backend the recordings, or a JSON file of your own, go to `POST /api/v1/verify`, `/diff` and `/doctor`.
- **Drafts are checked while you type**, with the doubtful words marked in the text. The checker in the browser is held to `opsweave.verify.checker` by `150` drafts (`frontend/tests/e2e/verify.spec.ts`).
- **Balanced or strict:** `POST /api/v1/diff` takes an optional `mode` (`balanced` by default) and repeats it in its answer. Until now only the command line had the strict setting. No threshold changed.
- **The Evaluation Studio and the Model Laboratory show `exp_m35_evidence_gate_calibration_v1`,** including what did not work: looking up past incidents finds the same kind of fault first in `18.9%` of cases, where a random pick would in `16.7%`, and among the first three in `30.0%`, where three random picks would in `42.3%`.
- The menu lists the daily tools first and the test records under "How it was tested".

### Fixed
- The Evaluation Studio said that a search for similar incidents by service name "never" finds the same fault. That test leaves such incidents out, so it could not. The page now gives the random baseline instead (`36.3%` against `45.6%` for symptoms, `phase7_8_eval_v1`).

## [0.6.0] — 2026-12-25

> Backend and frontend share this version.

### Added
- **Milestone 22 — peer-relative silence features (`src/opsweave/common/silence.py`, `logs_v1.3.0`, `traces_v1.2.0`):** added 6 duration- and cluster-drop-invariant silence columns (`log_peer_drop_frac`, `log_excess_drop_log`, `log_drop_z`, `trace_peer_drop_frac`, `trace_excess_drop_log`, `trace_drop_z`) and evaluated them under whole-system holdout on OpenRCA 2.0 (`docs/experiment_reports/milestone_22_dead_service_visibility.md`, `experiments/evaluation/m22_silence_features_v1/results.json`). `C2` missed 3 of 4 pre-committed rules (`0.4577 -> 0.4622`, `PodFailure` `+0.0196`, `re2_healthy` `4/270 -> 5/270`) and was **not promoted** (`artifacts/m5_prod_v3/` unchanged).
- **Milestone 23 — trained upload scorer & 10-min healthy-baseline audit:** evaluated pure-core `m5_core_no_torch_v3` (zero `torch`, unchanged gate thresholds) against `generic_unsupervised_multimodal_v1` (`docs/experiment_reports/milestone_23_upload_ranker_and_long_baselines.md`, `experiments/evaluation/m23_upload_scorer_v1/results.json`). On real `10-min`-baseline healthy RCAEval recordings, the upload formula dropped to `14/360` (`3.89%`) false alarms (`0/60` on the paired subset, matching `m5_core_no_torch_v3`'s `0/60`). On OpenRCA 2.0 `m5_core_no_torch_v3` scored `0.5263` vs `0.3593`, but dropped on `RE3` zero-shot to `0.6778` (`< 0.75` floor), so `generic_unsupervised_multimodal_v1` remains the default upload scorer.
- **Milestone 24 — Nezha external test (`IntelligentDDS/Nezha`, MIT, `d8140101fdb4e7dfb60d3ef9f64706f382b68470`):** hash-verified `1,172` files (`data/manifests/nezha_manifest.json`), added `src/opsweave/ingestion/nezha/` converter, and evaluated `101` faults (`56` OB, `45` TT; `docs/experiment_reports/milestone_24_nezha_external_test.md`, `experiments/evaluation/nezha_external_v1/results.json`). Unfiltered Acc@1: `M5E_v3` `0.3267` vs upload formula `0.3861` (`-0.0594`, CI `[-0.1584, 0.0396]`); under the unchanged dual gate, `M5E_v3` answered `20/101` at `0.9500` `Acc@1|answered` vs `59/101` at `0.4915` for the formula. Live Docker Compose / OpenTelemetry Demo (`E12`) remains `NOT_MEASURED` (`2.10 GB` free RAM, Docker stopped).
- **Milestone 25 — hard-silence detector evaluation (`experiments/evaluation/m25_hard_silence_v1/results.json`):** zero-training disappearance rule lifted `PodFailure` `+0.4412` (`45` right, `0` wrong) with `8/8` `RE3` precision and `0/360` `RE2`/`RE3` healthy triggers, but failed non-`PodFailure` (`-0.0239`) and `orca_healthy` (`10/437 = 0.0229 > 0.02`) — not promoted.
- **Short-baseline (`< 10 min`) upload advisory warning:** `adapter.py`, `otel_adapter.py`, and `workflow.py` now compute `baseline_duration_s` and emit non-mutating `short_baseline_warning:...` in `warnings`/`data_quality_warnings` when `< 600.0 s`.
- **Milestones 26–27 — invariant features & Platt-calibrated LightGBM LambdaRank factorial (`src/opsweave/fusion/invariant_ranker.py`):** isolated `drop-7` raw count/degree cols (not the `6` silence cols) as the driver of `orca_healthy` FA (`31/437` keep-7 vs `50–56/437` drop-7; `18/437` zero-`torch` `m27a_core`), while `drop-7` lifted `RE3` zero-shot to `0.8556`.
- **Milestone 28 — promoted `artifacts/m5_prod_v4/` (`M5F_decoupled_lambdarank_v4_jsd_min10`):** decoupled ordering (`m27b_drop7_rel_78f`, `min_top_score = 0.48715`) from low-volume confidence gating (`m27a_rel_only_85f`, `min_confidence_score = 0.459535`); passed all 4 pre-committed promotion rules. `RE3` ZS **`0.8222 -> 0.8556`**, `ORCA2` `0.4966 -> 0.5080` (`Acc@1|ans` `0.684 -> 0.720`), `Nezha` `0.3267 -> 0.3366`, healthy FA **`4/270 -> 3/270` (`RE2`), `5/90 -> 2/90` (`RE3`), `42/437 -> 31/437` (`ORCA2`)** (`RE2` OOF `0.9259`, `LOFO` `0.9407`; `m5_prod_v1/v2/v3` untouched).
- **3D start page at `/`:** a walk through a machine hall built from real data-centre photographs. Scrolling leads from the alert to the faulty rack, its evidence, the abstention gate (real pipeline runs, exported by `scripts/export_landing_facts.py`) and a wall of `360` drives, one per recorded benchmark incident (`326` right first time, `34` red). The Command Centre moved from `/` to `/command`.
- **3D sidebar:** a server rack whose blades slide out, light up and show a photograph of the page on hover or focus. A patch cable is plugged into the current page.
- **Machine room** on `/command`, `/topology` and every report: each service is a cabinet lit from inside by its metrics, logs and traces findings. Cabinets open to their evidence, and the analysis can be replayed step by step. It replaces the 3D topology of `0.4.0` and the Optical Signal Loom of `0.5.0`.
- **3D on every page:** headers made of a wall of drives cut from a photograph, plates, keys and drawers with real depth, and a search dialog with photographs (`Ctrl+K`).
- **Still versions of everything 3D** for reduced motion, missing WebGL 2 and software rendering. `?3d=off` and `?3d=on` force either one.
- The chosen incident is part of the address on `/topology`, `/telemetry` and `/evidence` (`?investigation=<id>`).
- Telemetry uploads take files, chosen or dropped, besides pasted text.
- Metrics tables with a `service` column (one row per time and service), in the CLI, the API and the upload form.
- **Reports say when there was little data before the alert** (under 10 minutes), and the upload form asks for more. Every reason and warning from the backend is told in plain words, including those of the second, confidence-only model of `m5_prod_v4`.
- **Evaluation Studio and start page show `m5_prod_v4`** with its costs: `47.6%` right first guesses on `538` failures recorded by other teams, and fewer code faults answered than version 3. A new question lists what was tried and is not in use. The Model Laboratory marks experiments as in use, replaced or not in use.
- **External test on OpenRCA 2.0** (`437` cases, `docs/experiment_reports/milestone_21_openrca2_external_test.md`): the served ranker names the right service first in `49.7%` of cases, against `90.6%` on RCAEval. A ranker retrained on both datasets missed the promotion rules and is not used.

### Changed
- Evaluation Studio is ordered by five questions, with every experiment behind a drawer.
- Findings no stronger than in `95` of `100` healthy periods (logs `0.2238`, traces `0.3777`, `exp_contradiction_calibration_v1`) no longer count as standing out.
- All `69` ranker inputs, claims and findings have plain names. The exact wording that was checked stays below them.
- Removed `echarts` and `framer-motion`. Charts are plain, accessible HTML.

### Fixed
- Uploaded metrics with a `service` column were read as services named `cpu` and `latency`, and the example in the upload form had that shape. Both table layouts are read now, and text that is no table is refused with HTTP `400`.
- Web pages can read why the API refused a request that was too large (`413`) or one too many (`429`). Without CORS headers on those answers, a dropped file over 1 MB only showed "Failed to fetch". CORS preflights no longer count towards the rate limit.
- The web app no longer calls every HTTP `403` a missing right: a refusal by something in front of the backend is shown as it is.
- `data/runtime_postmortems/` is ignored by git, as `docs/postmortems/README.md` says.
- The browser tests run the public demo as it is deployed, without build settings and under a non-local address. The live test also covers uploads with an analyst key on a read-only backend.

## [0.5.0] — 2026-12-24

### Added
- **Optical Signal Loom 3D Hero (`frontend/components/optical-loom-3d.tsx`):** Pure TypeScript Three.js `0.188.0` elevated 3-tier dark-glass monolith rack array (`RoundedBoxGeometry`, `MeshPhysicalMaterial`, companion smoked-glass passive bays, `InstancedMesh` plinth LEDs, curved `TubeGeometry` optical fiber conduits, additive HDR data-packet pulses, feathered sapphire horizon laser beam) rendered via `EffectComposer` + `RenderPass` + `UnrealBloomPass` + `OutputPass` with `DPR <= 2`, `IntersectionObserver`/`visibilitychange` pause, `webglcontextlost`/`prefers-reduced-motion` SVG poster fallback, raycast hover tooltip, tier switcher (`All Tiers` / `Callers` / `Core` / `Data`), and modality conduit tint sync.
- **Precision Design System & Navigation:** Linear-style `mask-composite: exclude` 1px mouse-tracked spotlight borders (`.ops-border-spot`), pointer-local tactile press ripple controls (`SignalLink`, `TactileGlassButton`), collapsible grouped obsidian glass sidebar (`OBSERVE / INVESTIGATE / VERIFY / SYSTEM`) with sapphire `layoutId` active pill, and `Ctrl+K` / `⌘K` `CommandPalette`.
- **Editorial Landing & Real Telemetry Atlas:** Four locally bundled Wikimedia Commons CC-licensed photographs (`ornl-summit.jpg`, `cern-server-aisle.jpg`, `fiber-optic.jpg`, `ibm-bluegene.jpg` credited in `ATTRIBUTION.md`) in scroll-linked `ParallaxAtlasCard` frames, interactive `demo-quickstart_csv` pipeline trace terminal (`node_timings` + SHA-256 prefixes), copyable Quickstart block, and `0–100%` **Incident Replay Scrubber** on `/topology` with upgraded beveled glass-prism cores and selective bloom.

### Fixed
- Fixed pre-existing `/settings` React hydration error `#418` by deferring `isStaticSnapshotMode()` and `getSessionConfig()` into `useEffect`.
- Replaced invalid Tailwind v3 opacity modifiers across 6 frontend files with bracket notation so active sidebar pills and glass surfaces render faithfully.
- Restored `COMMAND CENTRE` eyebrow label on `/` (`live-e2e`) and added `tabIndex={0}` + accessible labels to scrollable Quickstart `<pre>` and pipeline terminal regions (`axe` `scrollable-region-focusable`).
- Extended `frontend/tests/e2e/pages.spec.ts` with hero tier switcher, `Ctrl+K` palette, replay scrubber, and `390px` mobile overflow assertions (all 5/5 CI jobs green on PR `#22`).

## [0.4.0] — 2026-12-24

### Added
- **Schema `k-NN` shift-gated production ranker (`m5_prod_v3`, `M20`):** Added `src/opsweave/fusion/shift_gate.py` (`SchemaKnnShiftGate`, JSON-serializable, pure NumPy/pandas) and `scripts/build_m5_prod_v3_bundle.py`, promoting `M5E_knn_gated_oof_v3_jsd_min10` ahead of `m5_prod_v2` and `m5_prod_v1` in `OPSWEAVE_MODEL_BUNDLE=auto` (`service.py`, `attribution.py`). Fault-independent 7-feature pre-injection `k-NN (k=5)` achieved `OOF AUROC = 0.9721` (`RE2` vs `RE3`). Across `360` leak-free cases: Acc@1 **`0.8972 → 0.9056`**, MRR **`0.9384 → 0.9437`**, Brier Skill **`0.7969 → 0.8336`**, `RE2` OOF **`0.9333`**, `RE3` zero-shot **`0.7889 → 0.8222`**, `LOFO` `RE2` **`0.9444`** (zero regression).
- **Dual-gate floor semantics (`ADR-0013`, `M19`/`M21`):** Preserved `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517` unchanged (after catching that lowering `quiet_thr` raises `PL_RE3` to `13.33%`) and added model-aware global `min_top_score` floors (`TRI_BLEND_MIN_TOP_SCORE = 0.4693` for `M5C v2`, `KNN_GATED_V3_MIN_TOP_SCORE = 0.590887` for `M5E v3`). Rule A on `v3`: `PL_RE2=1.48%` (`4/270`), `PL_RE3=5.56%` (`5/90`), `RE2` fault coverage `88.15%` (`98.32%` Acc@1), `RE3` fault coverage **`66.67%` (`+26.67 pts`)** at `91.67%` Acc@1.
- **Dense Qdrant postmortem RAG upgrade (`M18a`):** `rrf_bm25_qdrant_cos_35` (`all-MiniLM-L6-v2`, `cos >= 0.35`) achieved **`17/17` (`100%`)** unanswerable rejection (`8/8` `v2`, `8/8` `v3`, `1/1` `postmortems_v1`) and **`R@3=1.0000`** across all 3 benchmarks (`4/4` adversarial poison chunks quarantined). Updated `service.py` optional dense path to index runbooks + postmortems, gate RRF on non-empty dense hits, and invalidate cache on postmortem ingest.
- **Calibrated lexical RAG unanswerable floor (`M16`):** Added `CALIBRATED_RRF_MIN_BM25 = 3.5` and `CALIBRATED_RRF_MIN_TFIDF = 0.105` (`required_tag is None` scoped), lifting combined `51`-chunk `rrf_hybrid` unanswerable rejection `0.625 → 1.000` (`8/8`) with zero recall loss.
- **`CrossModalGAT` quad-blend & `LOFO` evaluation (`M16`/`M18b`/`M18c`):** Evaluated batched GPU `CrossModalGAT` quad-blend (`0.8917` Acc@1 vs `0.8972` `v2` — not promoted), nested `RE2`-quiet placebo calibration across `360` pre-injection baseline call graphs, and `LOFO` multi-task fault-head ablation (`mt_weight=0.0` lifted unseen `loss` `0.7333 → 0.7556`).
- **Observability & Webhook HMAC (`M17`):** Added bounded-label Prometheus counters (`opsweave_postmortem_ingests_total`, `opsweave_advisory_disagreements_total`, `opsweave_webhook_rejections_total`), optional `OPSWEAVE_ALERTMANAGER_WEBHOOK_SECRET` constant-time HMAC-SHA256 verification (`X-OpsWeave-Signature-256: sha256=<hex>`), updated all 3 notebooks (`34` tracked experiments), synced `docs/research/paper_draft.md`, `model_cards.md`, and `decision_log.md` (`ADR-0012`/`ADR-0013`).

## [0.3.0] — 2026-12-24

### Added
- **Sparse-log JSD masking & leak-free `m5_prod_v2` challenger (`ADR-0012`):** `analyze_case_logs` defaults to `min_jsd_window_count=10` (`logs_v1.2.0`; `0` kept for `v1` reproduction). Preserved `artifacts/m5_prod_v1/` untouched and trained `artifacts/m5_prod_v2/` (`M5C_tri_blend_oof_v2_jsd_min10`, selected via `OPSWEAVE_MODEL_BUNDLE=auto`). Across `360` faulty + `360` healthy placebo windows: `M5C` Acc@1 `0.8917 -> 0.8972` (`RE3` zero-shot `0.7667 -> 0.7889`, `RE3-TT` `0.9000 -> 0.9667`, `ECE-10` `-0.000143`, `Acc@1|answered` `0.9957`); unsupervised fallback Acc@1 `0.5778 -> 0.5861` (`RE2-SS` `0.5667 -> 0.6222`), `ADR-0010` healthy false alarms halved (`1.11% -> 0.56%` pooled `360`, `2.22% -> 1.11%` `RE3`).
- **Phase 7 postmortem RAG ingestion:** Added `src/opsweave/retrieval/postmortems.py` (`64 KiB` cap, strict `doc_id` regex, secret redaction before disk write, `trust_level="untrusted_document"`, whole-document prompt-injection quarantine), 4 benchmark-derived lab postmortems under `docs/postmortems/` (`20` chunks), `POST /api/v1/knowledge/postmortems` (`analyst` RBAC, audited, OpenAPI `24` paths), CLI `opsweave ingest-postmortem`, and round-robin unfiltered search merge.
- **Calibrated advisory cross-modality disagreement (`ADR-0012`):** Fitted strictly on `RE2` quiet placebo windows (`n=245`, `q99`, `20%` margin: `cusum_max > 17572.5`, `log_template_jsd > 0.4985`, `trace_self_p95_log_ratio > 0.6502`) yielding `0.0%` `RE2` / `1.1%` `RE3` placebo vs `8.1%` real faults (`21/29` contain GT among disagreeing leaders, falsifying forced abstention). Wired into `workflow.py` as a non-abstaining warning.
- **Obsidian Signal Observatory 3D Frontend (`M14` + `M14b`):** Upgraded all 10 routes with live **Three.js `0.188.0` WebGL 3D Topology** (`OrbitControls`, stratified `Callers / Core / Data` tiers, animated call pulses, blast rings, raycast tooltip, ego-network Node Inspector, camera presets, safe Canvas 2D fallback), **Framer Motion `15.0.3`**, `Space Grotesk` / `Inter` / `JetBrains Mono`, 3 offline CC-licensed Wikimedia Commons photos (`ATTRIBUTION.md`), **BYO Telemetry Upload Studio** (`/incidents`), **Postmortem Ingest Drawer** (`/knowledge`), **SHA-256 copy & trust filter pills** (`/evidence`), **Experiment JSON Inspector** (`/models`), **Retention Dry-Run Preview** (`/settings`), and `M13` / Sparse-JSD / `ADR-0012` charts (`/evaluation`).

### Fixed
- Updated `frontend/lib/api.ts` (removed hardcoded `v0.1.0` mutation message; honored `source_type` filtering in static snapshot mode) and `scripts/export_static_demo.py` (added 4 `M12`/`M13` experiments & `20` postmortem chunks → `734.1 KiB`, `30` experiments, `51` knowledge chunks).
- Switched React Flow on `/topology` from `forceColorMode="light"` to `forceColorMode="dark"`.

## [0.2.1] — 2026-12-24

### Added
- **Workflow limits:** Optional node timeouts (`OPSWEAVE_NODE_TIMEOUT_S` / `node_timeout_s`) and cooperative cancellation (`cancel_event`), excluding `human_review` pauses.
- **Live-backend browser CI & stale-snapshot badge:** `AppShell` displays snapshot export date and warns when `>7` days old; `live-e2e` CI job tests real `uvicorn` FastAPI + SQLite + Next.js 16 in Chromium.
- **Deploy/Trivy CI & gated PyPI publish:** `deploy-checks` runs `helm lint`/`template`, `docker build`, live container `/api/v1/health` & `/api/v1/readiness`, and `aquasecurity/trivy-action@v0.36.0`; `release.yml` adds a `/tmp` wheel smoke test and `vars.PYPI_PUBLISH_ENABLED`-gated PyPI Trusted Publishing.
- **Research artefacts:** 3 executed nbformat 4.5 notebooks under `notebooks/`, IEEE/arXiv-style `docs/research/paper_draft.md`, and sparse-log JSD saturation ablation (`720` windows: `min_count=10` cuts saturation `21.7% → 0.0%`, AUROC `0.6123 → 0.6730`).

### Fixed
- Installed `libgomp1` in `docker/api/Dockerfile` (required by `lightgbm` on `python:3.12-slim`; verified live in CI container smoke test — also fixes Render & HF Spaces Docker deploys).
- Fixed `KeyError: 'sufficiency_decision'` in `compose_report` and `human_review` when a workflow is cancelled or times out before reaching `sufficiency_gate`.

## [0.2.0] — 2026-12-24

### Added
- **Multimodal false-alarm replay (`E12-offline-multimodal`, `360` cases):** `25.93M` Drain3 log lines and `57.34M` trace spans across `RE2-{OB,SS,TT}` and `RE3-{OB,SS,TT}`. Unsupervised blend false alarms fell `60.3% → 3.3%` under `ADR-0010`.
- **Calibrated quiet-window floor (`ADR-0011`):** `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517` (fitted on `RE2` quiet windows `n=245`, `alpha=0.05`) cuts zero-shot `RE2 → RE3` `E6_lgbm` false alarms `12.2% → 4.4%` and LOSO `16.4% → 5.6%` (`87.5%` fault coverage, `94.6%` Acc@1; `M5C OOF` `95.1%` Acc@1).
- **Inline telemetry upload API (`POST /api/v1/investigations/from-telemetry`, `analyst`):** Supports `tabular` (CSV/JSONL) and `otlp` (Prometheus + OTLP/JSON) parsed in ephemeral temp dirs with concurrency-safe incident upsert (`8/8` concurrent `201`).
- **Admin retention purge (`POST /api/v1/admin/retention/purge`),** bounded rate-limit bucket eviction (`4,096` cap), optional non-PII OpenTelemetry node tracing (`OPSWEAVE_OTEL_ENABLED=false` default across `19` nodes), and in-process API load benchmark (`experiments/evaluation/api_load_smoke_v1/`).
- **PostgreSQL 17 CI job (`postgres-migrations`):** Verified Alembic `upgrade head` / `compare_metadata` / `downgrade base` parity on live PostgreSQL 17 (`CI #22` green).
- **Evaluation UI:** Added `E12-offline-multimodal (360 cases)` + `ADR-0011` table on `/evaluation` and refreshed static demo snapshot (`v0.2.0`).
- Healthy-window abstention gate. On `375` fault-free windows (metrics only), false alarms fell from `80.0%` to `3.7%`; answers on real faults fell from `49.1%` to `40.0%`.
- Investigations can pause for an analyst and resume through `POST /api/v1/investigations/{id}/review`, with approve and reject controls in the UI.
- `/metrics` endpoint, four Prometheus alert rules and a Grafana dashboard.
- Request body limit (`OPSWEAVE_MAX_BODY_BYTES`, default 1 MiB).
- Browser, mobile and accessibility tests, mobile navigation, and dependency vulnerability checks in CI.

### Changed
- Next.js 16, React Flow 13, ECharts 6 and lucide-react 1.
- `/api/v1/health` is exempt from the rate limit.

### Fixed
- Gaps in uploaded telemetry are no longer read as zeros.
- Claims fail when they quote numbers missing from their evidence, or evidence from another incident.
- Validation errors use the standard error format and never echo input.
- Quickstart ground-truth labels name the injected service instead of copying the model's answer.
- Migration `0002` adds the incident status index that migrations never created. Databases created by the app already have it.

## [0.1.1] — 2026-12-23

### Fixed
- Bundled `quickstart_incident/`, `quickstart_otlp/`, and `docs/runbooks/` inside the wheel (`src/opsweave/demo_data/`, `+34.8 KiB`) via `importlib.resources` so `opsweave demo` works from any working directory after `pip install`.

## [0.1.0] — 2026-12-23

### Added
- **Benchmark coverage:** All `9/9` RCAEval suites (`735/735` real failure cases, `49.65M` Drain3 log lines, `110.71M` trace spans, `7,154` non-causal call edges).
- **Models & Calibration:** `M0`/`M1`, `M4`, `M5A` (`RE2-TT 0.9889`), `M5B` GPU `CrossModalGatedMLP`, `M5B-Listwise`, `M5C_tri_blend_oof_v1` leak-free live serving (`360` cases: Acc@1 `0.8917`, Acc@3 `0.9861`, BSS `0.7979`, ECE `0.0069`), `M6A` conformal + `M7B` WCP/NexCP, `M6B` MicroRCA PPR, `M6C` PSI drift, `M7A`/`M7C` batched `CrossModalGAT` + multi-task fault-class head.
- **RAG & Agent Safety:** Hybrid BM25+TF-IDF RRF, optional embedded Qdrant + `all-MiniLM-L6-v2` dense search, bounded 19-node LangGraph workflow, deterministic verifier (`E8` `15/15` caught vs `0/15` OFF), native `system` role Ollama provider + `v2.1` post-generation safety sanitizer.
- **Open-Source Platform:** FastAPI v1 (`20` OpenAPI paths, SQLite/Alembic, RBAC, SSE, Alertmanager v4 webhook, TreeSHAP, Markdown/Slack/Discord/PagerDuty exports), Next.js 15 Command Centre (`13/13` routes), installable `opsweave` CLI (`demo`/`investigate`/`investigate-otlp`/`status`/`serve`), BYO CSV/JSONL/Parquet & OTLP/Prometheus adapters, read-only Helm v2 chart, CycloneDX 1.5 SBOM (`95` components), Dependabot, OSS templates, release workflow, and Graphify onboarding map.
