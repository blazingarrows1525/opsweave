"""Ranker inputs for a converted case, built with the analyzers used for the training data."""

from __future__ import annotations

import numpy as np
import pandas as pd

from opsweave.config.settings import DetectorParams
from opsweave.fusion.multimodal_runner import _topology_features_for_case
from opsweave.ingestion.openrca2.converter import ConvertedCase
from opsweave.logs.analyzer import analyze_case_logs
from opsweave.metrics.detectors import analyze_case_metrics
from opsweave.preprocessing.rcaeval_metrics import _case_to_long_table
from opsweave.traces.analyzer import analyze_case_traces


def extract_features(
    case: ConvertedCase, incident_id: str, params: DetectorParams, *, seed: int = 42
) -> pd.DataFrame:
    """One row per candidate service. Mirrors ``extract_re2ob_multimodal_features``."""
    source = incident_id.split(":", 1)[-1]
    long_table, _ = _case_to_long_table(
        df=case.metrics,
        incident_id=incident_id,
        source_case_id=source,
        system_id=case.system_id,
        inject_raw=case.inject_s,
        time_unit="unix_s",
    )
    metrics = analyze_case_metrics(long_table.to_pandas(), incident_id, params, seed=seed)
    candidates = list(metrics.candidate_ids)
    logs = analyze_case_logs(
        case.logs[["timestamp", "container_name", "message"]],
        incident_id=incident_id,
        system_id=case.system_id,
        inject_time_s=case.inject_s,
        all_candidate_service_ids=candidates,
    )
    traces = analyze_case_traces(
        case.traces,
        incident_id=incident_id,
        system_id=case.system_id,
        inject_time_s=case.inject_s,
        source_case_id=source,
        all_candidate_service_ids=candidates,
    )
    merged = metrics.candidate_features.merge(
        logs.service_features.drop(columns=["incident_id"]), on="candidate_service_id", how="outer"
    ).merge(
        traces.service_features.drop(columns=["incident_id"]),
        on="candidate_service_id",
        how="outer",
    )
    merged["incident_id"] = incident_id
    merged["has_metrics"] = np.where(merged["n_metrics"].fillna(0.0) > 0, 1.0, 0.0)
    numbers = [c for c in merged.columns if c not in ("incident_id", "candidate_service_id")]
    merged[numbers] = merged[numbers].fillna(0.0)
    topology = _topology_features_for_case(merged, traces.observed_edges)
    return merged.merge(topology, on="candidate_service_id", how="left")
