# Local Setup Guide (Milestone 1)

Requires `uv >= 0.9` and Python 3.12 (`uv python install 3.12`).

```bash
uv sync --locked
uv run python scripts/inspect_environment.py
uv run python scripts/download_datasets.py --config configs/data/rcaeval_re1ob.yaml
uv run python scripts/validate_dataset.py --config configs/data/rcaeval_re1ob.yaml
uv run python scripts/preprocess_telemetry.py --config configs/data/rcaeval_re1ob.yaml
uv run python scripts/evaluate_model.py --config configs/models/m0_m1_metrics_baseline.yaml
uv run pytest
```