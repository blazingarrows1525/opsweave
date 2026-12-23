# OpsWeave Data Directory

- `raw/` (gitignored): Immutable downloaded benchmark archives/files with verified SHA-256 hashes. Never modify in place.
- `interim/` (gitignored): Quarantine manifests and intermediate conversion products.
- `processed/` (gitignored): Canonical Parquet datasets produced by `scripts/preprocess_telemetry.py`.
- `manifests/` (tracked): Source provenance manifests, SHA-256 checksums, dataset inventory CSV, and deterministic split manifests.
- `sample_fixtures/` (tracked): Tiny synthetic fixtures only (no licensed raw benchmark data) for deterministic unit/contract/regression tests.

## Safe cleanup note

Generated data under `data/raw/`, `data/interim/`, and `data/processed/` can be inspected before manual removal. Automated scripts in OpsWeave never delete data directories without explicit confirmation flags.