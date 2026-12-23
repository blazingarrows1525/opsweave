# Reproducibility Guide

All published numbers in OpsWeave trace strictly to JSON artefacts under `experiments/` plus SHA-256 provenance manifests under `data/manifests/`.

## Exact Reproduction Sequence
```bash
uv sync --locked
uv run python scripts/download_datasets.py --config configs/data/rcaeval_re1ob.yaml
uv run python scripts/download_datasets.py --config configs/data/rcaeval_re1ss.yaml
uv run python scripts/download_datasets.py --config configs/data/rcaeval_re1tt.yaml
uv run python scripts/download_datasets.py --config configs/data/rcaeval_re2ob.yaml
uv run python scripts/preprocess_telemetry.py --config configs/data/rcaeval_re1ob.yaml
uv run python scripts/preprocess_telemetry.py --config configs/data/rcaeval_re1ss.yaml
uv run python scripts/preprocess_telemetry.py --config configs/data/rcaeval_re1tt.yaml
uv run python scripts/evaluate_model.py --config configs/models/m0_m1_metrics_baseline.yaml
uv run python scripts/evaluate_model.py --config configs/models/m0_m1_re1ss.yaml
uv run python scripts/evaluate_model.py --config configs/models/m0_m1_re1tt.yaml
uv run python scripts/evaluate_cross_system.py --config configs/models/m0_m1_metrics_baseline.yaml
uv run python scripts/evaluate_multimodal.py --raw-dir data/raw/rcaeval_re2ob --out-dir experiments/fusion/re2ob_full_v1 --experiment-id exp_re2ob_full_multimodal_v1
uv run python scripts/evaluate_phase7_8.py
```

## Pinned Dataset Revision
- Repository: `phamquiluan/RCAEval` (MIT)
- Hugging Face commit SHA: `8b6c06a7a15bcecdbf70b611a13b789c5925dc17`
- Random seed across splits, detectors, bootstrap CIs, and models: `42`