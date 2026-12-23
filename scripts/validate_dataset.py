"""CLI: validate downloaded dataset cases and write data_quality_report.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from opsweave.common.logging import configure_logging
from opsweave.config.settings import DataConfig, load_yaml_model
from opsweave.ingestion.rcaeval.validator import validate_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    configure_logging()
    cfg = load_yaml_model(args.config, DataConfig)
    _, summary = validate_dataset(cfg)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
