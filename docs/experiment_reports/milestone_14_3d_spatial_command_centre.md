# Milestone 14 — Spatial 3D Command Centre & Full Frontend Audit

**Date:** 2026-12-24
**Branch:** `feat/v030-3d-command-centre`

## Audit Findings (Before → After)

| Area | Before (`v0.2.1`) | After (`M14`) |
|---|---|---|
| Visual language | Flat `#111827` rectangular cards, no loaded webfonts | **Obsidian Signal Observatory** (`#050810`), `Space Grotesk` / `Inter` / `JetBrains Mono` via `next/font/google`, glass hairlines, mouse-tracking specular spotlight cards & shimmer buttons |
| 3D visualization | None (2D grid React Flow only, `forceColorMode="light"`) | Live **Three.js `0.188.0` WebGL Spatial Topology** (`OrbitControls`, Z-axis stratified tiers `Callers / Core / Data`, curved `CatmullRomCurve3` conduits, animated request pulses, pulsing rank-#1 blast rings, raycast hover tooltip + ego-network highlight + safe 2D Canvas fallback with zero console errors) + dark-mode React Flow 2D schematic |
| Real photography | None | 3 bundled CC-licensed Wikimedia Commons photos (`ornl-summit.jpg`, `cern-server-aisle.jpg`, `fiber-optic.jpg`) with explicit [ATTRIBUTION.md](https://github.com/blazingarrows1525/opsweave/blob/v0.5.0/frontend/public/images/ATTRIBUTION.md) — zero external hotlinks |
| Motion | Static | `framer-motion` `15.0.3` `<MotionConfig reducedMotion="user">`, shared-layout nav pill, animated KPI odometers, spring entrances |
| Knowledge Centre | Search only (no filter pills, no ingest UI) | `source_type` filter pills (`All`, `Approved Runbooks`, `Postmortems`, `Historical Incidents`) + live **`POST /api/v1/knowledge/postmortems`** ingestion drawer with quarantine/redaction receipt |
| Investigation view | No `ADR-0012` callout or 3D jump link | Non-abstaining `ADR-0012` cross-modality disagreement callout + `Inspect 3D Topology` shortcut |
| Evaluation Studio | Ended at `M12` | Added `M13` `v2` vs `v1` head-to-head table, Sparse-JSD AUROC ECharts bar chart, and `ADR-0012` disagreement calibration table |
| Snapshot bugs found | `lib/api.ts` hardcoded `v0.1.0` & ignored `source_type`; `export_static_demo.py` omitted 4 `M12`/`M13` JSONs & `postmortems` | Fixed all three (`734.1 KiB` snapshot, `51` chunks: `31` runbooks + `20` postmortems) |

## Verification Status

- `tsc --noEmit` (`frontend`): passed (`0` errors).
- `ruff format` / `ruff check` on `scripts/export_static_demo.py`: passed.
- `npm run audit`: `0` vulnerabilities on `three@0.188.0`, `@types/three@0.188.0`, `framer-motion@15.0.3`.
- Full `next build`, Playwright + `axe-core` WCAG 2A/2AA, and `live-e2e`: **verified in GitHub Actions CI** (local free RAM `1.65 GiB / 15.25 GiB`).
- Local Docker Compose & live `E12` OpenTelemetry Demo: remain `NOT_MEASURED`.

## Milestone 14b — Remaining 5 Routes & Full 10/10 Visual Parity

- **`/incidents`:** `AtmosphereBanner` (`/images/cern-server-aisle.jpg`), live **BYO Telemetry Upload Studio** drawer (`POST /api/v1/investigations/from-telemetry`, pre-loaded synthetic CSV sample, isolated temp dir), client-side search filter, and color-coded modality chips.
- **`/telemetry`:** `AtmosphereBanner` (`/images/fiber-optic.jpg`), latency KPI deck (total ms, nodes run, timeline events, slowest node), glowing vertical modality timeline, and cyan→emerald gradient ECharts bar chart.
- **`/evidence`:** `AtmosphereBanner` (`/images/ornl-summit.jpg`), verified/rejected claim KPIs, trust-tier filter pills, and one-click SHA-256 copy buttons.
- **`/models`:** `AtmosphereBanner`, search/filter across all 30 experiment artefacts, interactive **Experiment JSON Inspector** drawer, and upgraded RE2-OB E1→E6 ablation chart.
- **`/settings`:** `AtmosphereBanner` (`<h1>Settings / Admin</h1>`), live FastAPI connection card, **Retention Purge Dry-Run Preview** (`POST /api/v1/admin/retention/purge`, `dry_run: true`), and formatted diagnostics.
- **`/evaluation`:** Upgraded all 20 remaining flat panels to `ops-glass rounded-2xl`.
- **Prior PR `#14` CI `#32` (`134fd56`):** 5 / 5 `success` (`quality`, `frontend` w/ Playwright+axe, `live-e2e`, `postgres-migrations`, `deploy-checks`).
