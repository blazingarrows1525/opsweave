"""Unit tests for Milestone 22 baseline-relative silence features."""

from __future__ import annotations

import numpy as np
import pandas as pd

from opsweave.common.silence import (
    LOG_SILENCE_COLS,
    SILENCE_FEATURE_COLS,
    TRACE_SILENCE_COLS,
    add_silence_features,
    compute_silence_arrays,
    detect_hard_silent_service,
)
from opsweave.fusion.multimodal_runner import _feature_groups
from opsweave.logs.analyzer import analyze_case_logs
from opsweave.traces.analyzer import analyze_case_traces


def test_cluster_wide_drop_and_unequal_window_cancel() -> None:
    norm = np.array([1000, 1000, 1000, 5], dtype="float64")
    # 75% cluster-wide drop for peers; service 2 dies completely; service 3 is below min_count.
    fault = np.array([250, 250, 0, 0], dtype="float64")
    peer_drop, excess_log, drop_z = compute_silence_arrays(norm, fault)
    assert peer_drop[0] == 0.0
    assert peer_drop[1] == 0.0
    assert peer_drop[2] == 1.0
    assert peer_drop[3] == 0.0
    assert excess_log[0] == 0.0
    assert excess_log[2] > 3.0
    assert drop_z[0] == 0.0
    assert drop_z[2] > 10.0


def test_all_dead_or_too_few_active_abstains() -> None:
    for norm, fault in (
        (np.array([5, 5]), np.array([0, 0])),
        (np.array([100]), np.array([0])),
        (np.array([100, 100, 100]), np.array([0, 0, 0])),
    ):
        p, e, z = compute_silence_arrays(norm, fault)
        assert np.all(p == 0.0) and np.all(e == 0.0) and np.all(z == 0.0)


def test_add_silence_features_and_modality_routing() -> None:
    df = pd.DataFrame(
        {
            "incident_id": ["a", "a", "a", "b", "b"],
            "candidate_service_id": ["s1", "s2", "s3", "s1", "s2"],
            "log_norm_count": [100.0, 100.0, 100.0, 50.0, 50.0],
            "log_fault_count": [100.0, 95.0, 0.0, 50.0, 50.0],
            "trace_norm_spans": [500.0, 500.0, 500.0, 0.0, 0.0],
            "trace_fault_spans": [500.0, 480.0, 0.0, 0.0, 0.0],
        }
    )
    out = add_silence_features(df)
    assert out.loc[2, "log_peer_drop_frac"] == 1.0
    assert out.loc[2, "trace_peer_drop_frac"] == 1.0
    assert out.loc[3, "log_peer_drop_frac"] == 0.0
    assert out.loc[3, "trace_drop_z"] == 0.0
    groups = _feature_groups(list(out.columns))
    assert set(LOG_SILENCE_COLS) <= set(groups["E2_logs_only"])
    assert set(TRACE_SILENCE_COLS) <= set(groups["E3_traces_only"])
    assert set(SILENCE_FEATURE_COLS) <= set(groups["E6_all_plus_topology"])


def test_analyzers_emit_silence_columns() -> None:
    empty_logs = pd.DataFrame(columns=["timestamp", "container_name", "message"])
    lres = analyze_case_logs(
        empty_logs,
        incident_id="t:1",
        system_id="t",
        inject_time_s=100,
        all_candidate_service_ids=["t:a", "t:b"],
    )
    assert set(LOG_SILENCE_COLS) <= set(lres.service_features.columns)

    empty_traces = pd.DataFrame(
        columns=[
            "traceID",
            "spanID",
            "serviceName",
            "parentSpanID",
            "startTime",
            "duration",
            "statusCode",
        ]
    )
    tres = analyze_case_traces(
        empty_traces,
        incident_id="t:1",
        system_id="t",
        inject_time_s=100,
        source_case_id="c1",
        all_candidate_service_ids=["t:a", "t:b"],
    )
    assert set(TRACE_SILENCE_COLS) <= set(tres.service_features.columns)


def test_detect_hard_silent_service_requires_unique_alive_peers() -> None:
    svcs = ["a", "b", "c", "d"]
    norm = np.array([200, 200, 200, 20], dtype="float64")
    # Service b disappears completely while peers stay at 80%
    assert detect_hard_silent_service(svcs, norm, np.array([160, 0, 160, 16])) == "b"
    # Two services disappear -> cascading outage, return None
    assert detect_hard_silent_service(svcs, norm, np.array([0, 0, 160, 16])) is None
    # Cluster collapses (r_med < 0.25) -> return None
    assert detect_hard_silent_service(svcs, norm, np.array([10, 0, 10, 0])) is None
    # Low-baseline service vanishes -> ignored (norm < 50)
    assert detect_hard_silent_service(svcs, norm, np.array([180, 180, 180, 0])) is None
