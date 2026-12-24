"""CLI: download and verify the pinned OpenRCA 2.0 benchmark (2.9 GB)."""

from __future__ import annotations

from pathlib import Path

from opsweave.common.logging import configure_logging
from opsweave.ingestion.openrca2.downloader import download_openrca2


def main() -> None:
    configure_logging()
    summary = download_openrca2(
        Path("data/raw/openrca2_lite"), Path("data/manifests/openrca2_lite_manifest.json")
    )
    print(f"Verified {summary['file_count']} files ({summary['total_bytes']} bytes)")


if __name__ == "__main__":
    main()
