# Milestone Report — Node Timeouts, Live-Backend E2E, Deploy/Trivy CI, Notebooks & Paper Draft

**Date:** 2026-12-24
**Branch:** `feat/m12-audit-closures` (branched from `v0.2.0` @ `245ec69`)
**Evidence:** `tests/unit/test_workflow_limits.py`, `frontend/tests/live/live-backend.spec.ts`, `experiments/evaluation/sparse_jsd_ablation_v1/results.json`, `notebooks/*/*.ipynb`, `docs/research/paper_draft.md`

## Sequential Audit Closures Completed

1. **Phase 8 — Workflow node timeouts & cooperative cancellation** (`src/opsweave/agents/workflow.py`):
   - Added `node_timeout_s` (env `OPSWEAVE_NODE_TIMEOUT_S`) and `cancel_event: threading.Event` to `build_investigation_graph(...)`.
   - Excludes `human_review` (indefinite analyst pause) from timeouts; records `node_timeout:<name>:<s:.1f>s` / `node_cancelled:<name>`, marks OTel spans, and fails closed to `DATA_QUALITY_FAILURE`.
2. **Phase 10 — Live-backend Playwright E2E + stale-snapshot badge** (`frontend/playwright.live.config.ts`, `frontend/tests/live/live-backend.spec.ts`, `frontend/components/app-shell.tsx`):
   - Displays snapshot export date (`Static Snapshot v0.2.0 · YYYY-MM-DD`) and amber `Stale snapshot (>7d old)` warning when static snapshot age exceeds `7` days.
   - Added `live-e2e` CI job in `.github/workflows/ci.yml` running real `uvicorn opsweave.api.app:app` + SQLite + Next.js 16 browser assertions (`0` console errors, `0` HTTP `>=400`, verifies `Static Snapshot` badge is hidden when backed by FastAPI).
3. **Phase 11 — Deploy/Trivy CI & gated PyPI publishing** (`.github/workflows/ci.yml`, `.github/workflows/release.yml`):
   - Added `deploy-checks` CI job: `helm lint` + `helm template`, `docker build -f docker/api/Dockerfile`, container healthcheck/readiness smoke test, and pinned `aquasecurity/trivy-action@v0.36.0` scan (`HIGH`/`CRITICAL`, unfixed ignored).
   - Added standalone wheel smoke test from `/tmp` and `publish-pypi` job gated cleanly on `if: vars.PYPI_PUBLISH_ENABLED == 'true'` (`pypa/gh-action-pypi-publish@v1.14.3`, `id-token: write`, environment `pypi`).
4. **Phase 12 — Reproducible notebooks & paper draft**:
   - Created and executed 3 nbformat 4.5 notebooks reading only tracked `experiments/**/*.json`:
     - `notebooks/exploration/01_rcaeval_coverage_and_drift.ipynb`
     - `notebooks/modelling/02_fusion_conformal_and_gat_summary.ipynb`
     - `notebooks/evaluation/03_false_alarm_gates_and_llm_safety.ipynb`
   - Drafted [paper_draft.md](../research/paper_draft.md) grounded strictly in verified tracked JSON outputs.
5. **Research follow-on — Sparse-log JSD saturation ablation (`720` windows)**:
   - `experiments/evaluation/sparse_jsd_ablation_v1/results.json`: masking services with `< 10` logs in either window cuts healthy saturation **`21.7% → 0.0%`**, lowers placebo `p95` **`1.0000 → 0.2325`**, and boosts healthy-vs-faulty AUROC **`0.6123 → 0.6730`** (`RE3-SS`: `0.6494 → 0.7956`; `RE3-TT`: `0.5922 → 0.6933`; `RE3-OB`: `1.0000`). Ready for a future `v2` retrain of `artifacts/m5_prod_v1/`.

## Still Pending External Actions
- PyPI Trusted Publishing registration (`vars.PYPI_PUBLISH_ENABLED` stays unset until user registers `opsweave` on `pypi.org`).
- Free live backend deploy (Render/HF Spaces) and local live Docker Compose `E12` OTel Demo trials (`RAM Free` was `1.63 GiB`).
