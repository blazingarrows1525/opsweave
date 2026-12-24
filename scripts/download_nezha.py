"""Download and verify the pinned Nezha dataset (FSE 2023, MIT)."""

from __future__ import annotations

from pathlib import Path

from opsweave.ingestion.nezha.downloader import download_nezha


def main() -> None:
    summary = download_nezha(
        raw_dir=Path("data/raw/nezha"),
        manifest_path=Path("data/manifests/nezha_manifest.json"),
    )
    print(summary)


if __name__ == "__main__":
    main()
