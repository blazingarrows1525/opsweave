"""CLI: transform raw RCAEval metrics into canonical partitioned Parquet."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from opsweave.common.logging import configure_logging
from opsweave.config.settings import DataConfig, load_yaml_model
from opsweave.preprocessing.rcaeval_metrics import preprocess_rcaeval_metrics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--cv-folds", type=int, default=5)
    args = parser.parse_args()
    configure_logging()
    cfg = load_yaml_model(args.config, DataConfig)
    lineage = preprocess_rcaeval_metrics(cfg, cv_folds=args.cv_folds)
    print(
        json.dumps(
            {k: v for k, v in lineage.items() if k != "partition_hashes"},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
