"""Revision-pinned download of the OpenRCA 2.0 benchmark (455 cases), checked against the Hub."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from huggingface_hub import HfApi, snapshot_download
from huggingface_hub.hf_api import RepoFile

from opsweave.common.logging import get_logger
from opsweave.common.security import ensure_within_directory, sha256_file

logger = get_logger(__name__)

REPO_ID = "anon-ops/ops-lite"
REVISION = "581eba39d0bfd2d397eded6cd7cbe3303255521a"
LICENCE = "Apache-2.0"
ALLOW_PATTERNS = ["README.md", "manifest.jsonl", "cases/*"]
MAX_ATTEMPTS = 6


def _git_blob_sha1(path: Path) -> str:
    data = path.read_bytes()
    header = f"blob {len(data)}\0".encode()
    return hashlib.sha1(header + data, usedforsecurity=False).hexdigest()


def _matches(path: Path, remote: RepoFile) -> bool:
    if not path.is_file() or path.stat().st_size != remote.size:
        return False
    if remote.lfs is not None:
        return sha256_file(path).lower() == remote.lfs.sha256.lower()
    return _git_blob_sha1(path) == remote.blob_id


def download_openrca2(raw_dir: Path, manifest_path: Path) -> dict[str, object]:
    """Download the pinned revision anonymously and verify every file against its published hash."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            snapshot_download(
                repo_id=REPO_ID,
                repo_type="dataset",
                revision=REVISION,
                allow_patterns=ALLOW_PATTERNS,
                local_dir=str(raw_dir),
                max_workers=4,
                token=False,
            )
            break
        except Exception as exc:
            if attempt == MAX_ATTEMPTS:
                raise
            logger.warning("download_retry", attempt=attempt, err=str(exc)[:200])
            time.sleep(60)

    remote = [
        entry
        for entry in HfApi(token=False).list_repo_tree(
            REPO_ID, repo_type="dataset", revision=REVISION, recursive=True, expand=False
        )
        if isinstance(entry, RepoFile)
        and (entry.path in ALLOW_PATTERNS or entry.path.startswith("cases/"))
    ]
    bad = [
        entry.path
        for entry in remote
        if not _matches(ensure_within_directory(raw_dir, raw_dir / entry.path), entry)
    ]
    if bad:
        msg = f"{len(bad)} files do not match the published hashes, first: {bad[:3]}"
        raise RuntimeError(msg)

    digest = hashlib.sha256()
    for entry in sorted(remote, key=lambda e: e.path):
        digest.update(f"{entry.path}\t{entry.size}\t{entry.blob_id}\n".encode())
    summary: dict[str, object] = {
        "source": f"https://huggingface.co/datasets/{REPO_ID}",
        "revision": REVISION,
        "licence": LICENCE,
        "file_count": len(remote),
        "total_bytes": sum(entry.size for entry in remote),
        "tree_sha256": digest.hexdigest(),
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    logger.info("download_verified", **summary)
    return summary
