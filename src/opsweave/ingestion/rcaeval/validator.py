"""Case-level and dataset-level validation with quarantine reporting."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

from opsweave.common.security import ensure_within_directory, normalise_service_name
from opsweave.common.timestamps import detect_unix_time_unit, unix_to_utc_datetime
from opsweave.config.settings import DataConfig
from opsweave.schemas.canonical import CaseQualityReport, TimeUnit


def split_metric_column(column_name: str) -> tuple[str, str]:
    """Split `{service}_{metric}` on the first underscore."""
    if "_" not in column_name:
        msg = f"Metric column lacks '_' delimiter: {column_name!r}"
        raise ValueError(msg)
    service_raw, metric_name = column_name.split("_", 1)
    if not service_raw.strip() or not metric_name.strip():
        msg = f"Metric column has empty service or metric segment: {column_name!r}"
        raise ValueError(msg)
    normalise_service_name(service_raw)
    return service_raw, metric_name


def validate_case_directory(
    case_dir: Path,
    source_dataset: str,
    system_id: str,
    *,
    has_label: bool = True,
) -> CaseQualityReport:
    """Validate one RCAEval metric-only case directory without silent drops."""
    case_id = case_dir.name
    incident_id = f"{source_dataset}:{case_id}"
    issues: list[str] = []

    metrics_path = case_dir / "metrics.parquet"
    inject_path = case_dir / "inject_time.txt"
    if not metrics_path.exists() or not inject_path.exists():
        missing_files = [p.name for p in (metrics_path, inject_path) if not p.exists()]
        return CaseQualityReport(
            incident_id=incident_id,
            source_case_id=case_id,
            metric_rows=0,
            metric_columns=0,
            long_point_count=0,
            service_count=0,
            duplicate_timestamp_count=0,
            missing_value_count=0,
            missing_value_ratio=1.0,
            non_finite_value_count=0,
            invalid_timestamp_count=0,
            unparseable_column_count=0,
            normal_timesteps=0,
            faulty_timesteps=0,
            has_logs=(case_dir / "logs.parquet").exists(),
            has_traces=(case_dir / "traces.parquet").exists(),
            has_root_cause_label=has_label,
            status="quarantined",
            issues=[f"missing_required_files:{','.join(missing_files)}"],
        )

    inject_raw_text = inject_path.read_text(encoding="utf-8").strip()
    inject_utc: datetime | None = None
    inject_raw_int: int | None = None
    time_unit: TimeUnit | None = None
    invalid_ts = 0
    try:
        inject_raw_int = int(inject_raw_text)
        time_unit = detect_unix_time_unit(inject_raw_int)
        inject_utc = unix_to_utc_datetime(inject_raw_int, expected_unit=time_unit)
    except ValueError as exc:
        invalid_ts += 1
        issues.append(f"invalid_inject_time:{exc}")

    df = pd.read_parquet(metrics_path)
    if "time" not in df.columns:
        return CaseQualityReport(
            incident_id=incident_id,
            source_case_id=case_id,
            metric_rows=len(df),
            metric_columns=len(df.columns),
            long_point_count=0,
            service_count=0,
            inject_time_utc=inject_utc,
            time_unit=time_unit,
            duplicate_timestamp_count=0,
            missing_value_count=0,
            missing_value_ratio=1.0,
            non_finite_value_count=0,
            invalid_timestamp_count=invalid_ts + 1,
            unparseable_column_count=0,
            normal_timesteps=0,
            faulty_timesteps=0,
            has_logs=(case_dir / "logs.parquet").exists(),
            has_traces=(case_dir / "traces.parquet").exists(),
            has_root_cause_label=has_label,
            status="quarantined",
            issues=[*issues, "missing_time_column"],
        )

    times = pd.to_numeric(df["time"], errors="coerce")
    bad_time_mask = times.isna()
    invalid_ts += int(bad_time_mask.sum())
    valid_times = times[~bad_time_mask].astype("int64")

    min_utc: datetime | None = None
    max_utc: datetime | None = None
    clock_skew = False
    dup_ts = int(valid_times.duplicated().sum())
    normal_steps = 0
    faulty_steps = 0

    if len(valid_times) > 0:
        if time_unit is None:
            try:
                time_unit = detect_unix_time_unit(int(valid_times.iloc[0]))
            except ValueError as exc:
                invalid_ts += len(valid_times)
                issues.append(f"invalid_metric_time_unit:{exc}")
        if time_unit is not None:
            min_raw = int(valid_times.min())
            max_raw = int(valid_times.max())
            try:
                min_utc = unix_to_utc_datetime(min_raw, expected_unit=time_unit)
                max_utc = unix_to_utc_datetime(max_raw, expected_unit=time_unit)
            except ValueError as exc:
                invalid_ts += 1
                issues.append(f"timestamp_range_error:{exc}")
            if not valid_times.is_monotonic_increasing:
                clock_skew = True
                issues.append("non_monotonic_timestamps")
            if inject_raw_int is not None:
                normal_steps = int((valid_times < inject_raw_int).sum())
                faulty_steps = int((valid_times >= inject_raw_int).sum())
                if normal_steps == 0:
                    issues.append("empty_normal_window")
                if faulty_steps == 0:
                    issues.append("empty_faulty_window")

    metric_cols = [c for c in df.columns if c != "time"]
    unparseable_cols = 0
    services: set[str] = set()
    for col in metric_cols:
        try:
            svc_raw, _ = split_metric_column(str(col))
            services.add(f"{system_id}:{normalise_service_name(svc_raw)}")
        except ValueError:
            unparseable_cols += 1
            issues.append(f"unparseable_column:{col}")

    values_arr = (
        df[metric_cols].to_numpy(dtype="float64", na_value=np.nan)
        if metric_cols
        else np.empty((0, 0))
    )
    total_cells = int(values_arr.size)
    missing_count = int(np.isnan(values_arr).sum()) if total_cells else 0
    non_finite_count = int(np.isinf(values_arr).sum()) if total_cells else 0
    missing_ratio = float(missing_count / total_cells) if total_cells else 0.0

    if dup_ts > 0:
        issues.append(f"duplicate_timestamps:{dup_ts}")
    if non_finite_count > 0:
        issues.append(f"non_finite_values:{non_finite_count}")
    if missing_count > 0:
        issues.append(f"missing_values:{missing_count}")

    status: Literal["valid", "warning", "quarantined"] = "valid"
    critical_prefixes = (
        "invalid_inject_time",
        "invalid_metric_time_unit",
        "timestamp_range_error",
        "missing_time_column",
        "empty_normal_window",
        "empty_faulty_window",
        "missing_required_files",
    )
    if (
        invalid_ts > 0
        or unparseable_cols > 0
        or any(iss.startswith(critical_prefixes) for iss in issues)
    ):
        status = "quarantined"
    elif issues:
        status = "warning"

    return CaseQualityReport(
        incident_id=incident_id,
        source_case_id=case_id,
        metric_rows=len(df),
        metric_columns=len(metric_cols),
        long_point_count=total_cells,
        service_count=len(services),
        min_timestamp_utc=min_utc,
        max_timestamp_utc=max_utc,
        inject_time_utc=inject_utc,
        time_unit=time_unit,
        duplicate_timestamp_count=dup_ts,
        missing_value_count=missing_count,
        missing_value_ratio=round(missing_ratio, 6),
        non_finite_value_count=non_finite_count,
        invalid_timestamp_count=invalid_ts,
        unparseable_column_count=unparseable_cols,
        normal_timesteps=normal_steps,
        faulty_timesteps=faulty_steps,
        has_logs=(case_dir / "logs.parquet").exists(),
        has_traces=(case_dir / "traces.parquet").exists(),
        has_root_cause_label=has_label,
        clock_skew_detected=clock_skew,
        status=status,
        issues=issues,
    )


def validate_dataset(cfg: DataConfig) -> tuple[list[CaseQualityReport], dict[str, object]]:
    """Validate all cases listed in cases.parquet for the configured dataset subset."""
    cases_parquet = ensure_within_directory(cfg.raw_dir, cfg.raw_dir / "cases.parquet")
    idx_df = pd.read_parquet(cases_parquet)
    subset = idx_df[idx_df["dataset"] == cfg.source_dataset].sort_values("case")

    reports: list[CaseQualityReport] = []
    for row in subset.to_dict(orient="records"):
        case_id = str(row["case"])
        case_dir = ensure_within_directory(cfg.raw_dir, cfg.raw_dir / case_id)
        has_label = pd.notna(row["root_cause_service"]) and bool(
            str(row["root_cause_service"]).strip()
        )
        reports.append(
            validate_case_directory(
                case_dir,
                source_dataset=cfg.source_dataset,
                system_id=cfg.system_id,
                has_label=has_label,
            )
        )

    quarantined = [r for r in reports if r.status == "quarantined"]
    warnings = [r for r in reports if r.status == "warning"]
    summary: dict[str, object] = {
        "dataset": cfg.source_dataset,
        "manifest_id": cfg.manifest_id,
        "total_cases": len(reports),
        "valid_cases": sum(1 for r in reports if r.status == "valid"),
        "warning_cases": len(warnings),
        "quarantined_cases": len(quarantined),
        "total_metric_rows": sum(r.metric_rows for r in reports),
        "total_long_points": sum(r.long_point_count for r in reports),
        "total_missing_values": sum(r.missing_value_count for r in reports),
        "total_non_finite_values": sum(r.non_finite_value_count for r in reports),
        "total_duplicate_timestamps": sum(r.duplicate_timestamp_count for r in reports),
        "total_invalid_timestamps": sum(r.invalid_timestamp_count for r in reports),
        "total_unparseable_columns": sum(r.unparseable_column_count for r in reports),
        "min_timestamp_utc": min(
            (r.min_timestamp_utc.isoformat() for r in reports if r.min_timestamp_utc is not None),
            default=None,
        ),
        "max_timestamp_utc": max(
            (r.max_timestamp_utc.isoformat() for r in reports if r.max_timestamp_utc is not None),
            default=None,
        ),
        "quarantined_case_ids": [r.source_case_id for r in quarantined],
        "warning_case_ids": [r.source_case_id for r in warnings],
    }

    cfg.interim_dir.mkdir(parents=True, exist_ok=True)
    report_path = cfg.interim_dir / "data_quality_report.json"
    payload = {"summary": summary, "cases": [r.model_dump(mode="json") for r in reports]}
    report_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if quarantined:
        q_dir = cfg.interim_dir / "quarantine"
        q_dir.mkdir(parents=True, exist_ok=True)
        (q_dir / "quarantined_cases.json").write_text(
            json.dumps([r.model_dump(mode="json") for r in quarantined], indent=2) + "\n",
            encoding="utf-8",
        )
    return reports, summary
