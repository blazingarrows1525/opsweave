# Contributing to OpsWeave

Thank you for contributing to **OpsWeave**! Every pull request should keep the platform reproducible, read-only by default, and grounded in measured evidence.

## Local Setup

```bash
uv sync --locked
uv run --no-sync python -m opsweave.cli demo
```

Optional frontend setup (`Node.js 22+`):

```bash
cd frontend
npm ci
npm run dev
```

## Required Quality Checks

Before opening a PR, please ensure:

```bash
uv run --no-sync ruff check src tests scripts
uv run --no-sync ruff format --check src tests scripts
uv run --no-sync mypy src/opsweave
uv run --no-sync pytest -m "not integration"
```

And if you changed `frontend/`:

```bash
cd frontend
npm run typecheck
npm run build
```

## Project Rules

1. **Zero fabrication:** Never invent metrics, citations, or benchmark results. Mark unexecuted checks `NOT_MEASURED`.
2. **Keep core CI lightweight:** Do not add heavy GPU/ML extras (`torch`, `qdrant-client`, `sentence-transformers`) to `pyproject.toml` / `uv.lock`. Gate optional imports cleanly inside functions and add `# type: ignore[...,unused-ignore]` when mypy checks both with and without stubs.
3. **Never commit raw datasets, `.db`, `.env`, secrets, or model weights (`artifacts/*`).**
4. **Read-only by default:** v1 must not execute shell commands or mutate target infrastructure. Keep `OPSWEAVE_ALLOW_REMOTE_LLM=false`.
5. **Correlation != causation:** Keep `is_causal=False` on observed call graphs and ranking scores.

## Pull Request Checklist

- [ ] Tests added/updated and passing cleanly without gitignored local datasets
- [ ] `ruff`, `mypy --strict`, and `frontend` checks green
- [ ] Documentation or model card updated if behavior/metrics changed
