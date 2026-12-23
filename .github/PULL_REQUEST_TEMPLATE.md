## Summary

- What changed and why?

## Verification

- [ ] `uv run --no-sync ruff check src tests scripts` & `ruff format --check`
- [ ] `uv run --no-sync mypy src/opsweave`
- [ ] `uv run --no-sync pytest -m "not integration"`
- [ ] `frontend` `npm run typecheck && npm run build` (if UI touched)

## Safety & Honesty Check

- [ ] No raw datasets, secrets, `.env`, `.db`, or model weights committed
- [ ] Core `uv.lock` remains CPU-light (no mandatory GPU/vector deps)
- [ ] Any unmeasured check explicitly labelled `NOT_MEASURED`
