"""Revision-pinned download of the Nezha benchmark (MIT, FSE 2023), hash-verified."""

from __future__ import annotations

import hashlib
import json
import tarfile
import tempfile
from pathlib import Path

import httpx

from opsweave.common.logging import get_logger
from opsweave.common.security import ensure_within_directory

logger = get_logger(__name__)

REPO_OWNER_NAME = "IntelligentDDS/Nezha"
REVISION = "d8140101fdb4e7dfb60d3ef9f64706f382b68470"
LICENCE = "MIT"
WANTED_PREFIXES = ("construct_data/", "rca_data/")
WANTED_FILES = ("LICENSE",)


def _git_blob_sha1(path: Path) -> str:
    data = path.read_bytes()
    header = f"blob {len(data)}\0".encode()
    return hashlib.sha1(header + data, usedforsecurity=False).hexdigest()


def _fetch_expected_blobs() -> list[dict[str, object]]:
    url = f"https://api.github.com/repos/{REPO_OWNER_NAME}/git/trees/{REVISION}?recursive=1"
    resp = httpx.get(url, timeout=60, follow_redirects=True)
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("truncated"):
        msg = "GitHub tree response was truncated; cannot verify full manifest."
        raise RuntimeError(msg)
    return [
        entry
        for entry in payload["tree"]
        if entry.get("type") == "blob"
        and (str(entry["path"]) in WANTED_FILES or str(entry["path"]).startswith(WANTED_PREFIXES))
    ]


def _extract_archive(archive_path: Path, raw_dir: Path) -> int:
    extracted = 0
    with tarfile.open(archive_path, mode="r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            parts = Path(member.name).parts
            if len(parts) < 2:
                continue
            rel = "/".join(parts[1:])
            if rel not in WANTED_FILES and not rel.startswith(WANTED_PREFIXES):
                continue
            dest = ensure_within_directory(raw_dir, raw_dir / rel)
            if dest.exists() and dest.stat().st_size == member.size:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(member)
            if src is None:
                continue
            with src, dest.open("wb") as out:
                while chunk := src.read(1024 * 1024):
                    out.write(chunk)
            extracted += 1
    return extracted


def _verify_files(raw_dir: Path, expected: list[dict[str, object]]) -> list[str]:
    bad: list[str] = []
    for entry in expected:
        rel = str(entry["path"])
        target = ensure_within_directory(raw_dir, raw_dir / rel)
        exp_size = int(str(entry["size"]))
        exp_sha = str(entry["sha"])
        if not target.is_file() or target.stat().st_size != exp_size:
            bad.append(rel)
            continue
        if _git_blob_sha1(target) != exp_sha:
            bad.append(rel)
    return bad


def download_nezha(raw_dir: Path, manifest_path: Path) -> dict[str, object]:
    """Download pinned Nezha archive and verify every file against Git blob SHA-1."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    expected = _fetch_expected_blobs()
    bad = _verify_files(raw_dir, expected)
    if bad:
        tar_url = f"https://codeload.github.com/{REPO_OWNER_NAME}/tar.gz/{REVISION}"
        with tempfile.TemporaryDirectory(prefix="opsweave_nezha_") as tmp:
            archive = Path(tmp) / "nezha.tar.gz"
            with httpx.stream("GET", tar_url, timeout=300, follow_redirects=True) as resp:
                resp.raise_for_status()
                with archive.open("wb") as out:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                        out.write(chunk)
            extracted = _extract_archive(archive, raw_dir)
            logger.info("nezha_extracted", extracted_files=extracted)
        bad = _verify_files(raw_dir, expected)
        if bad:
            msg = f"{len(bad)} Nezha files failed Git blob SHA-1 verification, first: {bad[:5]}"
            raise RuntimeError(msg)

    digest = hashlib.sha256()
    total_bytes = 0
    for entry in sorted(expected, key=lambda e: str(e["path"])):
        rel = str(entry["path"])
        size = int(str(entry["size"]))
        sha = str(entry["sha"])
        total_bytes += size
        digest.update(f"{rel}\t{size}\t{sha}\n".encode())

    summary: dict[str, object] = {
        "source": f"https://github.com/{REPO_OWNER_NAME}",
        "revision": REVISION,
        "licence": LICENCE,
        "file_count": len(expected),
        "total_bytes": total_bytes,
        "tree_sha256": digest.hexdigest(),
        "verification_method": "github_git_tree_blob_sha1",
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    logger.info("nezha_download_verified", **summary)
    return summary
