# OpsWeave Reshape: The Evidence Gate for Deploys, Incidents, and AI SRE Agents

Date: **2026-12-25**. Branches: `feat/m31-diff-live-mcp` (`B+C`), `feat/m32-verify-truth-gate` (`A+C`), `feat/m33-doctor-auditor` (`E`), `feat/m34-reshape-memory-calibrate-ui` (full 3-phase reshape).

## Why Reshape?

Across Milestones `1–28`, OpsWeave earned real benchmark rigor (`RCAEval`, `OpenRCA 2.0`, `Nezha`, `M5F_decoupled_lambdarank_v4_jsd_min10`, abstention gates, zero-hallucination verification). Yet three adoption barriers blocked regular real-world open-source use:

1. **CSV upload friction** — nobody exports CSVs during an outage or deploy.
2. **Research-first framing** — daily engineers care about PRs, canaries, postmortems, and AI agent accuracy, not benchmark factorials.
3. **Domain transfer gap** — `m5_prod_v4` scores `0.4758` pooled on external datasets (`OpenRCA 2.0` + `Nezha`), while uploads run an unsupervised formula.

## Architecture After the Reshape (Zero New Core Dependencies, Zero `torch`)

All five practical workflows share one normalized read-only contract (`src/opsweave/connectors/snapshot.py: TelemetrySnapshot`) and preserve `is_causal=False` ("Correlation is not causal certainty."):

| Workflow | Module / CLI | GitHub Action | MCP Tool (`opsweave mcp`) | API Endpoint |
|---|---|---|---|---|
| Live connectors (read-only `GET`) | `src/opsweave/connectors/` (`opsweave connect-check`) | — | Used by all tools | — |
| **B.** Deploy / canary / load-test gate | `src/opsweave/diff/` (`opsweave diff`, exit `0`/`1`/`2`) | `.github/actions/opsweave-diff` | `opsweave_diff_window`, `opsweave_check_silence` | `POST /api/v1/diff` |
| **A.** Postmortem & AI-claim truth-gate | `src/opsweave/verify/` (`opsweave verify`) | `.github/actions/opsweave-verify` | `opsweave_verify_report` | `POST /api/v1/verify` |
| **E.** Observability blind-spot auditor | `src/opsweave/doctor/` (`opsweave doctor`) | — | `opsweave_doctor` | `POST /api/v1/doctor` |
| **Memory.** Git-native symptom fingerprints | `src/opsweave/memory/` (`opsweave remember` / `similar`) | — | `opsweave_find_similar` | — |
| **Calibration.** Healthy noise-floor fitting | `src/opsweave/calibrate/` (`opsweave calibrate`) | — | — | — |

## What Was Reused Directly (Zero Duplicated Math)

- `src/opsweave/metrics/detectors.py: exceedance_counts`
- `src/opsweave/verification/verifier.py: HEALTHY_EXCEEDANCE_THRESHOLD` (`0.41203703703703703`)
- `src/opsweave/common/silence.py: compute_silence_arrays`, `detect_hard_silent_service` (`M22`/`M25`)
- `src/opsweave/common/redaction.py: redact_sensitive_text`, `detect_prompt_injection_signals`
- `src/opsweave/common/security.py: sha256_bytes`

## Frontend Front Door

- New interactive route **`/workbench`** (`Evidence Gate`), matching the existing `plate`/`key`/`well` design tokens with zero new runtime dependencies.
- Landing hero adds `"Try the Evidence Gate"` beside `"Open the app"`.
- `/evaluation` and `/models` remain fully intact for reproducible research provenance.
