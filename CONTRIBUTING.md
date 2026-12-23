# Contributing to OpsWeave

## Core Engineering Rules

1. **Model-first development**: Backend API routes and frontend views follow passing data/model gates.
2. **Evidence over confidence**: Do not fabricate metrics, labels, dataset counts, or causal claims.
3. **No raw datasets or secrets in Git**: Raw telemetry lives under `data/raw/` (gitignored), model weights under `artifacts/` (gitignored).
4. **Decision log**: Record material architectural or methodological choices in `docs/architecture/decisions/`.
5. **Reproducibility**: Pin dataset revisions, SHA-256 checksums, random seeds, split IDs, and `uv.lock`.

## Local Checks

```bash
uv sync --locked
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
uv run mypy src/opsweave
uv run pytest
```