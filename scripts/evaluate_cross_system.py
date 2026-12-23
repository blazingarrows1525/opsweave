"""CLI: run Experiment E10 cross-system holdout across RE1-OB, RE1-SS, and RE1-TT."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from opsweave.common.logging import configure_logging
from opsweave.config.settings import EvaluationConfig, load_yaml_model
from opsweave.evaluation.cross_system import run_cross_system_e10


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("experiments/metrics/e10_cross_system_re1/results.json"),
    )
    args = parser.parse_args()
    configure_logging()
    cfg = load_yaml_model(args.config, EvaluationConfig)
    specs = {
        "RE1-OB": (
            Path("data/processed/rcaeval_re1ob"),
            Path("experiments/metrics/re1ob_m0_m1_v1/candidate_features.parquet"),
        ),
        "RE1-SS": (
            Path("data/processed/rcaeval_re1ss"),
            Path("experiments/metrics/re1ss_m0_m1_v1/candidate_features.parquet"),
        ),
        "RE1-TT": (
            Path("data/processed/rcaeval_re1tt"),
            Path("experiments/metrics/re1tt_m0_m1_v1/candidate_features.parquet"),
        ),
    }
    report = run_cross_system_e10(specs, cfg, args.output)
    print(json.dumps({"experiment_id": report["experiment_id"], "output": str(args.output)}))


if __name__ == "__main__":
    main()
