"""Reproducible, revision-pinned downloader for RCAEval subsets."""

from __future__ import annotations

import csv
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from huggingface_hub import snapshot_download

from opsweave.common.logging import get_logger
from opsweave.common.security import ensure_within_directory, sha256_file
from opsweave.common.timestamps import unix_to_utc_datetime
from opsweave.config.settings import DataConfig
from opsweave.schemas.canonical import DatasetManifest, DownloadedFileRecord

logger = get_logger(__name__)


def _verify_existing_manifest(manifest_path: Path, raw_dir: Path, cfg: DataConfig) -> bool:
    """Return True if an existing manifest matches revision and all local SHA-256 hashes."""
    if not manifest_path.exists():
        return False
    manifest = DatasetManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    if manifest.hf_revision != cfg.hf_revision or manifest.hf_repo_id != cfg.hf_repo_id:
        msg = (
            f"Refusing to silently overwrite revision {manifest.hf_revision} "
            f"with {cfg.hf_revision}. Remove or version raw_dir explicitly."
        )
        raise RuntimeError(msg)
    for rec in manifest.files:
        file_path = ensure_within_directory(raw_dir, raw_dir / rec.relative_path)
        if not file_path.exists() or file_path.stat().st_size != rec.size_bytes:
            return False
        if sha256_file(file_path) != rec.sha256:
            return False
    return True


def _build_inventory_rows(
    cases_parquet: Path,
    raw_dir: Path,
    manifest_files: dict[str, DownloadedFileRecord],
    cfg: DataConfig,
    downloaded_at_utc: str,
) -> list[dict[str, str | int | bool]]:
    """Build dataset_inventory.csv rows strictly from verified downloaded files."""
    df = pd.read_parquet(cases_parquet)
    subset = df[df["dataset"] == cfg.source_dataset].sort_values("case")
    if len(subset) != cfg.expected_case_count:
        msg = (
            f"Expected {cfg.expected_case_count} cases for {cfg.source_dataset}, "
            f"found {len(subset)} in cases.parquet"
        )
        raise ValueError(msg)

    rows: list[dict[str, str | int | bool]] = []
    for row in subset.to_dict(orient="records"):
        case_id = str(row["case"])
        case_prefix = f"{case_id}/"
        case_files = sorted(
            (rec for rel, rec in manifest_files.items() if rel.startswith(case_prefix)),
            key=lambda r: r.relative_path,
        )
        if not case_files:
            msg = f"Missing downloaded files for case {case_id} under {raw_dir}"
            raise FileNotFoundError(msg)

        time_start = int(row["time_start"])
        time_end = int(row["time_end"])
        rows.append(
            {
                "dataset_name": cfg.source_dataset,
                "dataset_version": cfg.manifest_id,
                "source_url": cfg.source_url,
                "source_revision": cfg.hf_revision,
                "downloaded_at_utc": downloaded_at_utc,
                "licence": cfg.licence,
                "usage_constraints": cfg.usage_constraints,
                "case_id": case_id,
                "system_name": str(row["system_name"]),
                "fault_type": str(row["fault"]),
                "root_cause_service_label": str(row["root_cause_service"]),
                "has_metrics": True,
                "has_logs": bool(row["has_logs"]),
                "has_traces": bool(row["has_traces"]),
                "has_topology": False,
                "start_time_utc": unix_to_utc_datetime(time_start, expected_unit="unix_s")
                .isoformat()
                .replace("+00:00", "Z"),
                "end_time_utc": unix_to_utc_datetime(time_end, expected_unit="unix_s")
                .isoformat()
                .replace("+00:00", "Z"),
                "raw_file_paths": ";".join(r.relative_path for r in case_files),
                "raw_file_hashes": ";".join(r.sha256 for r in case_files),
                "estimated_size_bytes": sum(r.size_bytes for r in case_files),
                "notes": (
                    f"n_metrics={int(row['n_metrics'])};"
                    f"n_timesteps={int(row['n_timesteps'])};"
                    f"repetition={int(row['repetition'])}"
                ),
            }
        )
    return rows


def download_rcaeval_subset(cfg: DataConfig) -> DatasetManifest:
    """Download a pinned RCAEval subset idempotently and record SHA-256 provenance."""
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    cfg.raw_dir.mkdir(parents=True, exist_ok=True)
    cfg.manifest_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = cfg.manifest_dir / f"{cfg.dataset_name}_manifest.json"
    inventory_path = cfg.manifest_dir / "dataset_inventory.csv"

    if _verify_existing_manifest(manifest_path, cfg.raw_dir, cfg):
        logger.info("dataset_already_verified", manifest=str(manifest_path), rev=cfg.hf_revision)
        return DatasetManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))

    last_exc: Exception | None = None
    for attempt in range(1, cfg.max_retries + 1):
        try:
            logger.info(
                "downloading_rcaeval_subset",
                repo_id=cfg.hf_repo_id,
                revision=cfg.hf_revision,
                patterns=cfg.allow_patterns,
                attempt=attempt,
            )
            snapshot_download(
                repo_id=cfg.hf_repo_id,
                repo_type="dataset",
                revision=cfg.hf_revision,
                allow_patterns=cfg.allow_patterns,
                local_dir=str(cfg.raw_dir),
                max_workers=4,
            )
            last_exc = None
            break
        except Exception as exc:
            last_exc = exc
            if attempt < cfg.max_retries:
                backoff_s = min(2**attempt, 16)
                logger.warning("download_retry", attempt=attempt, backoff_s=backoff_s, err=str(exc))
                time.sleep(backoff_s)
    if last_exc is not None:
        raise last_exc

    file_records: list[DownloadedFileRecord] = []
    for path in sorted(p for p in cfg.raw_dir.rglob("*") if p.is_file()):
        rel_parts = path.relative_to(cfg.raw_dir).parts
        if ".cache" in rel_parts:
            continue
        safe_path = ensure_within_directory(cfg.raw_dir, path)
        rel_str = safe_path.relative_to(cfg.raw_dir.resolve()).as_posix()
        file_records.append(
            DownloadedFileRecord(
                relative_path=rel_str,
                size_bytes=safe_path.stat().st_size,
                sha256=sha256_file(safe_path),
            )
        )

    downloaded_at = datetime.now(tz=UTC).isoformat().replace("+00:00", "Z")
    manifest = DatasetManifest(
        manifest_id=cfg.manifest_id,
        dataset_name=cfg.dataset_name,
        source_dataset=cfg.source_dataset,
        source_url=cfg.source_url,
        hf_repo_id=cfg.hf_repo_id,
        hf_revision=cfg.hf_revision,
        licence=cfg.licence,
        usage_constraints=cfg.usage_constraints,
        downloaded_at_utc=downloaded_at,
        file_count=len(file_records),
        total_bytes=sum(r.size_bytes for r in file_records),
        files=file_records,
    )
    manifest_path.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )

    cases_parquet = ensure_within_directory(cfg.raw_dir, cfg.raw_dir / "cases.parquet")
    manifest_map = {r.relative_path: r for r in file_records}
    inv_rows = _build_inventory_rows(cases_parquet, cfg.raw_dir, manifest_map, cfg, downloaded_at)
    fieldnames = list(inv_rows[0].keys())
    merged: dict[tuple[str, str], dict[str, str | int | bool]] = {}
    if inventory_path.exists():
        with inventory_path.open("r", encoding="utf-8", newline="") as fh:
            for existing in csv.DictReader(fh):
                key = (existing.get("dataset_name", ""), existing.get("case_id", ""))
                merged[key] = dict(existing)
    for row_out in inv_rows:
        merged[(str(row_out["dataset_name"]), str(row_out["case_id"]))] = row_out
    with inventory_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for key in sorted(merged):
            writer.writerow(merged[key])

    logger.info(
        "download_verified",
        file_count=manifest.file_count,
        total_bytes=manifest.total_bytes,
        cases=len(inv_rows),
        manifest=str(manifest_path),
    )
    return manifest
