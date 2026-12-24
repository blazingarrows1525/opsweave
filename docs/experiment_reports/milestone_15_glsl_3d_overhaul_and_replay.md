# Milestone 15 — Full-Bleed GLSL 3D Spatial Overhaul, 3D Sidebar & Incident Replay

**Date:** 2026-12-24
**Branch:** `feat/v040-spatial-3d-overhaul`

## Art Direction & Research Basis
- Synthesized patterns from live web research (Igloo Inc., Lusion, Active Theory, Stripe Globe, Linear/Vercel/Resend spatial dark UI) and installed design skills (`build-awwwards-quality-sites`, `premium-3d-website`, `blue-laser-clean-glass-layout`, `shade-glass-button-press`, `design-spells`).
- Visual thesis: **Obsidian Laser Observatory** (`#03060d`) anchored by a razor-thin blue-cyan GLSL laser horizon, undulating holographic perspective grid floor, floating 3D perspective navigation rail, fingertip-local ripple glass buttons, and real CC-licensed supercomputer/datacenter photography framed inside 3D tilting glass plates with animated laser scanlines.

## What Was Built
1. **Global GLSL Ambient Shader Backdrop (`frontend/components/spatial-shader-bg.tsx`):** Undulating holographic wave grid + thin electric blue-cyan laser horizon + additive particle field. Pure GLSL ES 1.00 (no `fwidth` extension traps), pauses when `document.hidden`, respects `prefers-reduced-motion`, handles `webglcontextlost`, disposes all GPU objects, and falls back cleanly to a static CSS laser horizon poster.
2. **Full-Bleed Interactive 3D Hero (`frontend/components/hero-scene-3d.tsx` + `frontend/app/page.tsx`):** Layered rotating geodesic core + wireframe cage + 3 tilted orbital telemetry rings + glowing Bezier arcs + orbiting service satellites with mouse-parallax camera; interactive 4-stage pipeline explorer; 4-card vivid real-photo `PhotoStage3D` deck adding **`ibm-bluegene.jpg`** (CC BY-SA 2.0, documented in `ATTRIBUTION.md`).
3. **3D Spatial Floating Sidebar & `⌘K` Command Palette (`frontend/components/app-shell.tsx` + `command-palette.tsx`):** Detached frosted 3D glass rail with pointer-reactive perspective tilt (`rotateX`/`rotateY`), `translateZ`-elevated nav capsules, active laser left refraction bar, floating brand orb, and accessible keyboard-navigable `Ctrl/Cmd+K` jump dialog.
4. **3D Physics UI Primitives (`frontend/components/motion-ui.tsx`):** `Tilt3DCard` (spring pointer tilt + specular glare), `SignalLink` (fingertip-local radial press ripple wave), and `PhotoStage3D` (real photo plates with HUD corner ticks, animated vertical laser scan beam, and Z-elevated floating metric badge).
5. **Topology 3D GLSL Floor & Incident Replay Scrubber (`frontend/components/topology-3d.tsx` + `app/topology/page.tsx`):** Holographic wave floor plane beneath the Data tier + interactive `0–100%` replay scrubber (`Baseline → Pre-Inject → Fault Injection → Propagation & Ranking`) dynamically driving emissive heat, blast-ring shockwaves, and pulse speed (honestly labelled `is_causal = false`).

## Verification Status
- `frontend` `npm run typecheck` (`tsc --noEmit`): verified cleanly.
- Zero external image hotlinks; all 4 CC-licensed Wikimedia Commons photos bundled locally.
- Full `next build`, Playwright (10 routes + mobile + 3D toggle + Postmortem filter + Replay scrubber + `⌘K` palette + `axe-core` WCAG 2A/2AA), and `live-e2e`: **verified in GitHub Actions CI**.
- Local Docker Compose & live `E12` OpenTelemetry Demo: remain `NOT_MEASURED`.
