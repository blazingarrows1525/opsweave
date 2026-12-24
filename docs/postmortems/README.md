# Incident Postmortems (Benchmark-Derived & Operator-Submitted)

All documents currently stored in this directory are **benchmark-derived lab postmortem summaries** grounded strictly in tracked RCAEval experiment JSONs (`phamquiluan/RCAEval @ 8b6c06a7`). They are **not** real-world production outages.

Every postmortem chunk is indexed with:
- `source_type="postmortem"`
- `trust_level="untrusted_document"` (never auto-promoted to `approved_runbook`)
- Secret redaction (`redact_sensitive_text`) and prompt-injection screening (`detect_prompt_injection_signals`)

Operator-submitted postmortems uploaded via `POST /api/v1/knowledge/postmortems` or `opsweave ingest-postmortem` are persisted redacted under `OPSWEAVE_POSTMORTEMS_DIR` (default `data/runtime_postmortems/`, gitignored) rather than modifying this directory.
