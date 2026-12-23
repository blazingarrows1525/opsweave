"""CLI: download a pinned RCAEval dataset subset with SHA-256 manifest."""

from __future__ import annotations

import argparse
from pathlib import Path

from opsweave.common.logging import configure_logging
from opsweave.config.settings import DataConfig, load_yaml_model
from opsweave.ingestion.rcaeval.downloader import download_rcaeval_subset


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    configure_logging()
    cfg = load_yaml_model(args.config, DataConfig)
    manifest = download_rcaeval_subset(cfg)
    print(
        f"Verified {manifest.file_count} files ({manifest.total_bytes} bytes) "
        f"for {manifest.source_dataset}"
    )


if __name__ == "__main__":
    main()
