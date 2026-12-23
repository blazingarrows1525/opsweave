.PHONY: sync inspect download validate preprocess evaluate test lint typecheck check clean-dry-run

sync:
	uv sync --locked

inspect:
	uv run python scripts/inspect_environment.py

download:
	uv run python scripts/download_datasets.py --config configs/data/rcaeval_re1ob.yaml

validate:
	uv run python scripts/validate_dataset.py --config configs/data/rcaeval_re1ob.yaml

preprocess:
	uv run python scripts/preprocess_telemetry.py --config configs/data/rcaeval_re1ob.yaml

evaluate:
	uv run python scripts/evaluate_model.py --config configs/models/m0_m1_metrics_baseline.yaml

lint:
	uv run ruff check src tests scripts
	uv run ruff format --check src tests scripts

typecheck:
	uv run mypy src/opsweave

test:
	uv run pytest -m "not integration"

test-all:
	uv run pytest

check: lint typecheck test