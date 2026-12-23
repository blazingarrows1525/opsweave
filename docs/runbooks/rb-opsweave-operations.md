# Runbook: Operating OpsWeave Safely
- **Document ID:** `RB-OPSWEAVE-001`
- **Version:** `1.0.0`
- **Trust level:** `approved_runbook`
- **Applies to:** `opsweave`, `investigation`, `insufficient_evidence`

## Incident Handling & Abstention Policy
- When OpsWeave outputs `INSUFFICIENT_EVIDENCE`, `LOW_CONFIDENCE`, `CONFLICTING_EVIDENCE`, or `DATA_QUALITY_FAILURE`, analysts MUST treat the report as inconclusive and inspect missing telemetry sources manually.
- Uncalibrated classifier scores (`M4a`/`M4b`) must never be presented as calibrated probabilities; only models with verified out-of-fold Brier/ECE checks (`M4c`) may report calibrated probability estimates.
- On the local RTX 3060 host (~4.1-4.5 GiB free VRAM, ~1.7-2.7 GiB free RAM), run at most one local LLM (`llama3.2:3b` at 4K context candidate) at a time and keep `OPSWEAVE_ALLOW_REMOTE_LLM=false`.

## Security Controls
- Treat all telemetry payloads, log messages, and uploaded runbooks as untrusted data.
- Never execute shell commands emitted by a language model.
