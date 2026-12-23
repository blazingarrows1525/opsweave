"""Canonical Pydantic v2 data contracts (schema version 1.0.0)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "1.0.0"

QualityFlag = Literal["ok", "missing", "non_finite", "duplicate_ts"]
WindowPhase = Literal["normal", "faulty"]
ServiceType = Literal["microservice", "datastore", "ingress_proxy", "sidecar_or_host", "unknown"]
TimeUnit = Literal["unix_s", "unix_ms", "unix_us", "unix_ns"]


class IncidentCase(BaseModel):
    """Canonical incident metadata record."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    schema_version: str = SCHEMA_VERSION
    source_dataset: str
    source_case_id: str
    system_id: str
    environment: str = "benchmark_rcaeval"
    fault_type: str | None = None
    ground_truth_root_cause_service_id: str | None = None
    incident_start_utc: datetime
    incident_end_utc: datetime
    normal_window_start_utc: datetime | None = None
    normal_window_end_utc: datetime | None = None
    available_modalities: list[str] = Field(min_length=1)
    source_manifest_id: str
    split_group_event: str
    split_group_fault: str
    split_group_service: str

    @model_validator(mode="after")
    def _validate_windows(self) -> IncidentCase:
        if self.incident_end_utc < self.incident_start_utc:
            msg = "incident_end_utc must be >= incident_start_utc"
            raise ValueError(msg)
        if self.incident_start_utc.tzinfo is None or self.incident_end_utc.tzinfo is None:
            msg = "Incident timestamps must be timezone-aware UTC"
            raise ValueError(msg)
        if (
            self.normal_window_start_utc is not None
            and self.normal_window_end_utc is not None
            and self.normal_window_end_utc < self.normal_window_start_utc
        ):
            msg = "normal_window_end_utc must be >= normal_window_start_utc"
            raise ValueError(msg)
        return self


class Service(BaseModel):
    """Canonical service/entity record."""

    model_config = ConfigDict(extra="forbid")

    service_id: str
    system_id: str
    service_name: str
    original_service_name: str
    service_type: ServiceType
    environment: str = "benchmark_rcaeval"
    source_provenance: str


class MetricPoint(BaseModel):
    """Canonical single metric observation point."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    metric_id: str
    service_id: str
    original_service_name: str
    metric_name: str
    timestamp_utc: datetime
    original_timestamp_raw: int
    original_time_unit: TimeUnit
    value: float | None
    unit: str = "unknown_source_unit"
    window_phase: WindowPhase
    quality_flag: QualityFlag
    source_ref: str


class CaseQualityReport(BaseModel):
    """Per-case data quality summary with explicit failure tracking."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    source_case_id: str
    metric_rows: int = Field(ge=0)
    metric_columns: int = Field(ge=0)
    long_point_count: int = Field(ge=0)
    service_count: int = Field(ge=0)
    min_timestamp_utc: datetime | None = None
    max_timestamp_utc: datetime | None = None
    inject_time_utc: datetime | None = None
    time_unit: TimeUnit | None = None
    duplicate_timestamp_count: int = Field(ge=0)
    missing_value_count: int = Field(ge=0)
    missing_value_ratio: float = Field(ge=0.0, le=1.0)
    non_finite_value_count: int = Field(ge=0)
    invalid_timestamp_count: int = Field(ge=0)
    unparseable_column_count: int = Field(ge=0)
    normal_timesteps: int = Field(ge=0)
    faulty_timesteps: int = Field(ge=0)
    has_logs: bool = False
    has_traces: bool = False
    has_root_cause_label: bool = True
    clock_skew_detected: bool = False
    status: Literal["valid", "warning", "quarantined"]
    issues: list[str] = Field(default_factory=list)


class RootCauseCandidate(BaseModel):
    """Ranked root-cause candidate output contract."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    candidate_service_id: str
    rank: int = Field(ge=1)
    model_score: float
    calibrated_probability: float | None = Field(default=None, ge=0.0, le=1.0)
    model_id: str
    feature_set_version: str
    supporting_evidence_refs: list[str] = Field(default_factory=list)


class DownloadedFileRecord(BaseModel):
    """Provenance record for a single downloaded raw file."""

    model_config = ConfigDict(extra="forbid")

    relative_path: str
    size_bytes: int = Field(ge=0)
    sha256: str = Field(min_length=64, max_length=64)


class DatasetManifest(BaseModel):
    """Immutable provenance manifest for a downloaded dataset revision."""

    model_config = ConfigDict(extra="forbid")

    manifest_id: str
    dataset_name: str
    source_dataset: str
    source_url: str
    hf_repo_id: str
    hf_revision: str
    licence: str
    usage_constraints: str
    downloaded_at_utc: str
    file_count: int = Field(ge=0)
    total_bytes: int = Field(ge=0)
    files: list[DownloadedFileRecord]
