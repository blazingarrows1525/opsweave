# Canonical Data Dictionary — Schema v1.0.0

**Status:** Active for Milestone 1 (`IncidentCase`, `Service`, `MetricPoint`, `DataQualityReport`, `RootCauseCandidate`). Log/trace/dependency/evidence schemas will be finalised against real RE2-OB files before Phase 4 M2/M3.

## Global Rules
- All timestamps normalised to **UTC**, preserving `original_timestamp_raw` and `original_time_unit` (`unix_s`, `unix_ms`, `unix_us`, `unix_ns`).
- `service_id` format: `{system_id}:{normalised_service_name}` preserving `original_service_name`.
- Missing values, zeros, non-finite values, and duplicates are tagged separately via `quality_flag` — never silently dropped or imputed at rest.

## `IncidentCase` (`incidents.parquet`)
`incident_id`, `schema_version` (`1.0.0`), `source_dataset`, `source_case_id`, `system_id`, `environment`, `fault_type` (label — stripped at inference), `ground_truth_root_cause_service_id` (label — stripped at inference), `incident_start_utc`, `incident_end_utc`, `normal_window_start_utc`, `normal_window_end_utc`, `available_modalities`, `source_manifest_id`, `split_group_event`, `split_group_fault`, `split_group_service`.

## `Service` (`services.parquet`)
`service_id`, `system_id`, `service_name`, `original_service_name`, `service_type` (`microservice` | `datastore` | `ingress_proxy` | `sidecar_or_host` | `unknown`), `environment`, `source_provenance`.

## `MetricPoint` (`metrics_long.parquet`)
`incident_id`, `metric_id`, `service_id`, `original_service_name`, `metric_name`, `timestamp_utc`, `original_timestamp_raw`, `original_time_unit`, `value` (nullable float64), `unit` (`unknown_source_unit` unless upstream verified), `window_phase` (`normal` | `faulty`), `quality_flag` (`ok` | `missing` | `non_finite` | `duplicate_ts`), `source_ref` (`{case}/metrics.parquet#{col}`).

## `RootCauseCandidate` (Evaluation Output Contract)
`incident_id`, `candidate_service_id`, `rank` (1-indexed deterministic tie-break), `model_score` (raw score, NOT a probability unless calibrated), `calibrated_probability` (nullable), `model_id`, `feature_set_version`, `supporting_evidence_refs`.