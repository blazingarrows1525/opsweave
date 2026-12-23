"""CLI: evaluate M0/M1/M4 metrics baselines with grouped CV."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from opsweave.common.logging import configure_logging
from opsweave.config.settings import EvaluationConfig, load_yaml_model
from opsweave.evaluation.runner import run_metrics_baseline_evaluation


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    configure_logging()
    cfg = load_yaml_model(args.config, EvaluationConfig)
    report = run_metrics_baseline_evaluation(cfg)
    print(
        json.dumps(
            {
                "experiment_id": report["experiment_id"],
                "incident_count": report["incident_count"],
                "runtime_seconds": report["runtime_seconds"],
                "unsupervised_all_observed_entities": report["unsupervised_all_observed_entities"],
                "rc_point_detection_robust_z": report["rc_point_detection_robust_z"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
