"""Bounded-memory canonical Parquet preprocessor for RCAEval metric suites."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from opsweave.common.logging import get_logger
from opsweave.common.security import (
    classify_service_type,
    ensure_within_directory,
    make_service_id,
    normalise_service_name,
    sha256_file,
)
from opsweave.common.timestamps import detect_unix_time_unit, unix_to_utc_datetime
from opsweave.config.settings import DataConfig
from opsweave.evaluation.splits import build_split_manifest
from opsweave.ingestion.rcaeval.validator import split_metric_column, validate_dataset
from opsweave.schemas.canonical import SCHEMA_VERSION, IncidentCase, Service

logger = get_logger(__name__)

METRICS_LONG_SCHEMA = pa.schema(
    [
        ("incident_id", pa.string()),
        ("metric_id", pa.string()),
        ("service_id", pa.string()),
        ("original_service_name", pa.string()),
        ("metric_name", pa.string()),
        ("timestamp_utc", pa.timestamp("ns", tz="UTC")),
        ("original_timestamp_raw", pa.int64()),
        ("original_time_unit", pa.string()),
        ("value", pa.float64()),
        ("unit", pa.string()),
        ("window_phase", pa.string()),
        ("quality_flag", pa.string()),
        ("source_ref", pa.string()),
    ]
)


def _case_to_long_table(
    df: pd.DataFrame,
    incident_id: str,
    source_case_id: str,
    system_id: str,
    inject_raw: int,
    time_unit: str,
) -> tuple[pa.Table, dict[str, Service]]:
    """Transform one case's wide metrics DataFrame into canonical MetricPoint Arrow rows."""
    raw_times = df["time"].to_numpy(dtype="int64")
    scale = {"unix_s": 1_000_000_000, "unix_ms": 1_000_000, "unix_us": 1_000, "unix_ns": 1}[
        time_unit
    ]
    ts_ns = raw_times * scale

    is_dup_row = df["time"].duplicated(keep="first").to_numpy()
    window_phase_row = np.where(raw_times < inject_raw, "normal", "faulty")

    metric_cols = [str(c) for c in df.columns if c != "time"]
    n_rows = len(df)
    services: dict[str, Service] = {}

    cols_out: dict[str, list[pa.Array]] = {name: [] for name in METRICS_LONG_SCHEMA.names}

    ts_col_arrow = pa.array(ts_ns, type=pa.timestamp("ns", tz="UTC"))
    raw_ts_arrow = pa.array(raw_times, type=pa.int64())
    phase_arrow = pa.array(window_phase_row.tolist(), type=pa.string())
    time_unit_arrow = pa.array([time_unit] * n_rows, type=pa.string())
    unit_arrow = pa.array(["unknown_source_unit"] * n_rows, type=pa.string())
    incident_arrow = pa.array([incident_id] * n_rows, type=pa.string())
    raw_times_list = raw_times.tolist()

    for col in metric_cols:
        svc_raw, metric_name = split_metric_column(col)
        svc_norm = normalise_service_name(svc_raw)
        svc_id = make_service_id(system_id, svc_raw)
        if svc_id not in services:
            svc_type = classify_service_type(svc_raw)
            services[svc_id] = Service(
                service_id=svc_id,
                system_id=system_id,
                service_name=svc_norm,
                original_service_name=svc_raw,
                service_type=svc_type,  # type: ignore[arg-type]
                source_provenance=incident_id,
            )

        vals = df[col].to_numpy(dtype="float64", na_value=np.nan)
        is_nan = np.isnan(vals)
        is_inf = np.isinf(vals)
        qflags = np.full(n_rows, "ok", dtype=object)
        qflags[is_dup_row] = "duplicate_ts"
        qflags[is_inf] = "non_finite"
        qflags[is_nan] = "missing"
        val_clean = pa.array(np.where(is_inf, np.nan, vals), type=pa.float64(), from_pandas=True)

        m_ids = [f"{incident_id}:{svc_id}:{metric_name}:{t}" for t in raw_times_list]
        sref = f"{source_case_id}/metrics.parquet#{col}"

        cols_out["incident_id"].append(incident_arrow)
        cols_out["metric_id"].append(pa.array(m_ids, type=pa.string()))
        cols_out["service_id"].append(pa.array([svc_id] * n_rows, type=pa.string()))
        cols_out["original_service_name"].append(pa.array([svc_raw] * n_rows, type=pa.string()))
        cols_out["metric_name"].append(pa.array([metric_name] * n_rows, type=pa.string()))
        cols_out["timestamp_utc"].append(ts_col_arrow)
        cols_out["original_timestamp_raw"].append(raw_ts_arrow)
        cols_out["original_time_unit"].append(time_unit_arrow)
        cols_out["value"].append(val_clean)
        cols_out["unit"].append(unit_arrow)
        cols_out["window_phase"].append(phase_arrow)
        cols_out["quality_flag"].append(pa.array(qflags.tolist(), type=pa.string()))
        cols_out["source_ref"].append(pa.array([sref] * n_rows, type=pa.string()))

    table = pa.table(
        {name: pa.concat_arrays(arrs) for name, arrs in cols_out.items()},
        schema=METRICS_LONG_SCHEMA,
    )
    return table, services


def preprocess_rcaeval_metrics(cfg: DataConfig, *, cv_folds: int = 5) -> dict[str, object]:
    """Validate and convert an RCAEval metric suite into canonical partitioned Parquet."""
    reports, val_summary = validate_dataset(cfg)
    quarantined_ids = {r.source_case_id for r in reports if r.status == "quarantined"}

    cfg.processed_dir.mkdir(parents=True, exist_ok=True)
    parts_dir = cfg.processed_dir / "metrics_long"
    parts_dir.mkdir(parents=True, exist_ok=True)

    cases_parquet = ensure_within_directory(cfg.raw_dir, cfg.raw_dir / "cases.parquet")
    idx_df = pd.read_parquet(cases_parquet)
    subset = idx_df[idx_df["dataset"] == cfg.source_dataset].sort_values("case")

    incidents: list[IncidentCase] = []
    service_registry: dict[str, Service] = {}
    total_long_rows = 0
    part_hashes: dict[str, str] = {}

    for row in subset.to_dict(orient="records"):
        case_id = str(row["case"])
        if case_id in quarantined_ids:
            logger.warning("skipping_quarantined_case", case_id=case_id)
            continue

        case_dir = ensure_within_directory(cfg.raw_dir, cfg.raw_dir / case_id)
        inject_raw = int((case_dir / "inject_time.txt").read_text(encoding="utf-8").strip())
        time_unit = detect_unix_time_unit(inject_raw)
        df = pd.read_parquet(case_dir / "metrics.parquet").sort_values("time")

        incident_id = f"{cfg.source_dataset}:{case_id}"
        rc_raw = str(row["root_cause_service"])
        fault_raw = str(row["fault"])
        rc_svc_id = make_service_id(cfg.system_id, rc_raw)

        raw_times = df["time"].to_numpy(dtype="int64")
        normal_times = raw_times[raw_times < inject_raw]
        incident = IncidentCase(
            incident_id=incident_id,
            schema_version=SCHEMA_VERSION,
            source_dataset=cfg.source_dataset,
            source_case_id=case_id,
            system_id=cfg.system_id,
            fault_type=fault_raw,
            ground_truth_root_cause_service_id=rc_svc_id,
            incident_start_utc=unix_to_utc_datetime(inject_raw, expected_unit=time_unit),
            incident_end_utc=unix_to_utc_datetime(int(raw_times.max()), expected_unit=time_unit),
            normal_window_start_utc=(
                unix_to_utc_datetime(int(normal_times.min()), expected_unit=time_unit)
                if len(normal_times) > 0
                else None
            ),
            normal_window_end_utc=(
                unix_to_utc_datetime(int(normal_times.max()), expected_unit=time_unit)
                if len(normal_times) > 0
                else None
            ),
            available_modalities=["metrics"],
            source_manifest_id=cfg.manifest_id,
            split_group_event=f"{cfg.source_dataset}:{normalise_service_name(rc_raw)}:{fault_raw}",
            split_group_fault=f"{cfg.source_dataset}:{fault_raw}",
            split_group_service=f"{cfg.source_dataset}:{normalise_service_name(rc_raw)}",
        )
        incidents.append(incident)

        table, case_services = _case_to_long_table(
            df=df,
            incident_id=incident_id,
            source_case_id=case_id,
            system_id=cfg.system_id,
            inject_raw=inject_raw,
            time_unit=time_unit,
        )
        for svc_id, svc in case_services.items():
            service_registry.setdefault(svc_id, svc)

        part_path = ensure_within_directory(parts_dir, parts_dir / f"{case_id}.parquet")
        pq.write_table(table, part_path, compression="zstd")
        total_long_rows += table.num_rows
        part_hashes[case_id] = sha256_file(part_path)

    incidents_path = cfg.processed_dir / "incidents.parquet"
    services_path = cfg.processed_dir / "services.parquet"
    quality_path = cfg.processed_dir / "quality_reports.parquet"

    pd.DataFrame([inc.model_dump(mode="json") for inc in incidents]).to_parquet(
        incidents_path, index=False, compression="zstd"
    )
    pd.DataFrame(
        [
            svc.model_dump(mode="json")
            for svc in sorted(service_registry.values(), key=lambda s: s.service_id)
        ]
    ).to_parquet(services_path, index=False, compression="zstd")
    pd.DataFrame([r.model_dump(mode="json") for r in reports]).to_parquet(
        quality_path, index=False, compression="zstd"
    )

    split_manifest = build_split_manifest(incidents, n_splits=cv_folds, seed=cfg.random_seed)
    split_path = cfg.manifest_dir / f"{cfg.dataset_name}_splits.json"
    cfg.manifest_dir.mkdir(parents=True, exist_ok=True)
    split_path.write_text(json.dumps(split_manifest, indent=2) + "\n", encoding="utf-8")

    lineage: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "dataset_name": cfg.dataset_name,
        "source_dataset": cfg.source_dataset,
        "manifest_id": cfg.manifest_id,
        "hf_revision": cfg.hf_revision,
        "processed_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "incident_count": len(incidents),
        "quarantined_count": len(quarantined_ids),
        "service_count": len(service_registry),
        "total_long_rows": total_long_rows,
        "incidents_sha256": sha256_file(incidents_path),
        "services_sha256": sha256_file(services_path),
        "quality_reports_sha256": sha256_file(quality_path),
        "split_manifest_sha256": sha256_file(split_path),
        "validation_summary": val_summary,
        "partition_hashes": part_hashes,
    }
    (cfg.processed_dir / "lineage.json").write_text(
        json.dumps(lineage, indent=2) + "\n", encoding="utf-8"
    )
    logger.info(
        "preprocessing_complete",
        incidents=len(incidents),
        services=len(service_registry),
        total_long_rows=total_long_rows,
        quarantined=len(quarantined_ids),
    )
    return lineage
