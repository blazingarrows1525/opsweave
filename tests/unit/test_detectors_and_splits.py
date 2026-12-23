"""Unit and property tests for M0/M1 metric detectors, ranking metrics, and splits."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from opsweave.config.settings import DetectorParams
from opsweave.evaluation.metrics import (
    expected_calibration_error,
    rank_candidates,
    ranking_metrics_for_case,
    wilson_ci,
)
from opsweave.evaluation.splits import assert_no_group_overlap, build_split_manifest
from opsweave.metrics.detectors import analyze_case_metrics
from opsweave.schemas.canonical import IncidentCase


def _make_synthetic_case_df(seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ts = np.arange(1_700_000_000, 1_700_000_120, dtype="int64")
    inject = 1_700_000_060
    rows = []
    for svc in ("ob:adservice", "ob:cartservice", "ob:paymentservice"):
        base = rng.normal(loc=10.0, scale=0.5, size=len(ts))
        if svc == "ob:cartservice":
            base[ts >= inject] += 25.0  # clear spike strictly in faulty window
        for t, v in zip(ts, base, strict=True):
            rows.append(
                {
                    "incident_id": "SYNTH:1",
                    "metric_id": f"{svc}:cpu:{t}",
                    "service_id": svc,
                    "original_service_name": svc.split(":")[1],
                    "metric_name": "cpu",
                    "timestamp_utc": pd.Timestamp(t, unit="s", tz="UTC"),
                    "original_timestamp_raw": int(t),
                    "original_time_unit": "unix_s",
                    "value": float(v),
                    "unit": "unknown_source_unit",
                    "window_phase": "normal" if t < inject else "faulty",
                    "quality_flag": "ok",
                    "source_ref": f"synth/metrics.parquet#{svc}_cpu",
                }
            )
    return pd.DataFrame(rows)


def test_detectors_rank_injected_spike_first_and_are_deterministic() -> None:
    df = _make_synthetic_case_df(seed=7)
    params = DetectorParams()
    res1 = analyze_case_metrics(df, "SYNTH:1", params, seed=42)
    res2 = analyze_case_metrics(df, "SYNTH:1", params, seed=42)

    for det_name in ("M1a_robust_zscore_mad", "M1b_ewma", "M1c_cusum", "M1d_isolation_forest"):
        ranked = rank_candidates(res1.scores_by_detector[det_name])
        assert ranked[0][0] == "ob:cartservice", f"{det_name} ranked {ranked}"
        assert res1.scores_by_detector[det_name] == res2.scores_by_detector[det_name]
    assert res1.rc_detection_delay_s["ob:cartservice"] == 0.0
    assert (
        res1.scores_by_detector["M0a_random_uniform"]
        == res2.scores_by_detector["M0a_random_uniform"]
    )


def test_detectors_handle_missing_and_constant_series() -> None:
    df = _make_synthetic_case_df(seed=1)
    df.loc[(df["service_id"] == "ob:adservice") & (df["window_phase"] == "normal"), "value"] = 5.0
    df.loc[(df["service_id"] == "ob:paymentservice"), "value"] = np.nan
    res = analyze_case_metrics(df, "SYNTH:const", DetectorParams(), seed=42)
    assert np.isfinite(list(res.scores_by_detector["M1a_robust_zscore_mad"].values())).all()
    assert res.scores_by_detector["M1a_robust_zscore_mad"]["ob:paymentservice"] == 0.0


def test_ranking_metrics_and_calibration() -> None:
    scores = {"a": 10.0, "b": 10.0, "c": 5.0}
    assert rank_candidates(scores) == [("a", 10.0), ("b", 10.0), ("c", 5.0)]
    m = ranking_metrics_for_case(scores, "b")
    assert m["rank"] == 2.0
    assert m["acc_at_1"] == 0.0
    assert m["acc_at_3"] == 1.0
    assert m["mrr"] == pytest.approx(0.5)
    lo, hi = wilson_ci(10, 20)
    assert 0.0 <= lo <= 0.5 <= hi <= 1.0
    assert expected_calibration_error(np.array([0, 1]), np.array([0.0, 1.0])) == 0.0


@given(
    vals=st.lists(
        st.floats(min_value=-1e6, max_value=1e6, allow_nan=False), min_size=1, max_size=20
    )
)
def test_property_rank_candidates_is_total_and_stable(vals: list[float]) -> None:
    scores = {f"svc-{i}": v for i, v in enumerate(vals)}
    r1 = rank_candidates(scores)
    r2 = rank_candidates(dict(reversed(list(scores.items()))))
    assert r1 == r2
    assert len(r1) == len(scores)


def test_split_manifest_blocks_leakage() -> None:
    incidents = [
        IncidentCase(
            incident_id=f"RE1-OB:case_{i}",
            source_dataset="RE1-OB",
            source_case_id=f"case_{i}",
            system_id="ob",
            fault_type=fault,
            ground_truth_root_cause_service_id=f"ob:{svc}",
            incident_start_utc=datetime(2023, 5, 27, 12, 0, tzinfo=UTC),
            incident_end_utc=datetime(2023, 5, 27, 12, 10, tzinfo=UTC),
            available_modalities=["metrics"],
            source_manifest_id="m1",
            split_group_event=f"RE1-OB:{svc}:{fault}",
            split_group_fault=f"RE1-OB:{fault}",
            split_group_service=f"RE1-OB:{svc}",
        )
        for i, (svc, fault) in enumerate(
            [
                ("s1", "cpu"),
                ("s1", "cpu"),
                ("s2", "mem"),
                ("s3", "disk"),
                ("s4", "delay"),
                ("s5", "loss"),
            ]
        )
    ]
    manifest = build_split_manifest(incidents, n_splits=3, seed=42)
    assert manifest["incident_count"] == 6
    with pytest.raises(AssertionError, match="leakage"):
        assert_no_group_overlap(["a", "b"], ["g1", "g1"], {"a": 0, "b": 1})


def test_ewma_fast_path_matches_reference_loop() -> None:
    from opsweave.metrics.detectors import _ewma_scores

    rng = np.random.default_rng(123)
    norm = rng.normal(5.0, 0.8, size=50)
    full = np.concatenate([norm, rng.normal(8.0, 1.0, size=60)])
    fast = _ewma_scores(norm, full, 0.2, 1e-6)

    mean = float(np.mean(norm))
    std = max(float(np.std(norm)), 1e-6)
    asym = std * float(np.sqrt(0.2 / 1.8))
    z = mean
    ref = np.zeros(len(full), dtype="float64")
    for idx, val in enumerate(full):
        z = 0.2 * float(val) + 0.8 * z
        ref[idx] = abs(z - mean) / max(asym, 1e-6)
    np.testing.assert_allclose(fast, np.clip(ref, 0.0, 1.0e4), rtol=1e-12, atol=1e-12)


def test_new_metric_family_features_and_proxy_taxonomy() -> None:
    from opsweave.common.security import classify_service_type

    df = _make_synthetic_case_df(seed=3)
    extra = df[df["service_id"] == "ob:adservice"].copy()
    for m_name in ("latency-50", "latency-90", "workload"):
        part = extra.copy()
        part["metric_name"] = m_name
        part["metric_id"] = part["metric_id"].str.replace(":cpu:", f":{m_name}:")
        df = pd.concat([df, part], ignore_index=True)
    res = analyze_case_metrics(df, "SYNTH:extra", DetectorParams(), seed=42)
    for col in ("rz_latency_50", "rz_latency_90", "rz_workload"):
        assert col in res.candidate_features.columns
        assert np.isfinite(res.candidate_features[col].to_numpy()).all()
    assert classify_service_type("InboundPassthroughClusterIpv4") == "ingress_proxy"
