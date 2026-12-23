"""Absolute healthy-window gate, stricter claim checks, and missing-sample handling."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from opsweave.agents.workflow import build_investigation_graph
from opsweave.evaluation.no_fault import cusum_peak, placebo_threshold, wilson_interval
from opsweave.ingestion.generic.adapter import _service_cusum, build_signal_input_from_files
from opsweave.metrics.detectors import _cusum_scores
from opsweave.schemas.multimodal import EvidenceItem
from opsweave.verification.verifier import (
    HEALTHY_EXCEEDANCE_THRESHOLD,
    QUIET_CALIBRATED_MIN_TOP_SCORE,
    evaluate_evidence_sufficiency,
    verify_claim,
)


def _investigate(signal: dict[str, Any]) -> dict[str, Any]:
    out = build_investigation_graph().invoke(
        {
            "investigation_id": "inv",
            "incident_id": "inc",
            "system_id": "shop",
            "signal_summary_input": signal,
        },
        config={"configurable": {"thread_id": "inv"}},
    )
    return dict(out["report"])


def _write_metrics(path: Path, *, fault: bool) -> Path:
    rng = np.random.default_rng(7)
    rows = ["time,payment_cpu,cart_cpu,checkout_cpu"]
    for t in range(240):
        payment = 80.0 if fault and t >= 120 else 20.0
        values = rng.normal([payment, 15.0, 22.0], 1.0)
        rows.append(f"{t}," + ",".join(f"{v:.3f}" for v in values))
    path.write_text("\n".join(rows), encoding="utf-8")
    return path


@given(
    st.lists(st.floats(-1e3, 1e3), min_size=3, max_size=40),
    st.lists(st.one_of(st.floats(-1e3, 1e3), st.just(float("nan"))), min_size=1, max_size=40),
)
def test_property_vectorised_cusum_matches_reference(base: list[float], test: list[float]) -> None:
    b, t = np.asarray(base), np.asarray(test)
    reference = _cusum_scores(b, np.concatenate([b, t]), 0.5, 1e-6)[len(b) :].max()
    assert cusum_peak(b, t, k=0.5, eps=1e-6) == pytest.approx(reference, rel=1e-6, abs=1e-6)


def test_gate_threshold_is_the_published_experiment_value() -> None:
    path = Path("experiments/evaluation/e12_offline_no_fault_v1/results.json")
    published = json.loads(path.read_text(encoding="utf-8"))["pooled_thresholds"]
    assert published["faulty_tp_rate"]["alpha_0.05"] == HEALTHY_EXCEEDANCE_THRESHOLD


def test_placebo_threshold_and_interval() -> None:
    assert placebo_threshold(np.arange(1.0, 20.0), 0.05) == 19.0
    assert placebo_threshold(np.arange(5.0), 0.05) == float("inf")  # too few healthy windows
    assert wilson_interval(0, 0) == [0.0, 1.0]


def test_healthy_metrics_abstain_and_real_fault_is_answered(tmp_path: Path) -> None:
    reports = {
        fault: _investigate(
            build_signal_input_from_files(
                incident_id="inc",
                metrics_path=_write_metrics(tmp_path / f"{fault}.csv", fault=fault),
                alert_time=120.0,
                system_id="shop",
            )
        )
        for fault in (False, True)
    }
    assert reports[False]["status"] == "INSUFFICIENT_EVIDENCE"
    assert reports[False]["abstention_reason"].startswith("metrics_within_healthy_range:")
    assert reports[True]["status"] == "SUPPORTED_HYPOTHESIS"
    assert reports[True]["ranked_candidates"][0]["service_id"] == "shop:payment"


@pytest.mark.parametrize(
    ("modalities", "calibrated", "expected"),
    [
        (["metrics"], True, "INSUFFICIENT_EVIDENCE"),
        (["metrics", "logs"], False, "LOW_CONFIDENCE"),
        (["metrics", "logs"], True, "SUPPORTED_HYPOTHESIS"),
    ],
)
def test_quiet_metrics_policy(modalities: list[str], calibrated: bool, expected: str) -> None:
    decision = evaluate_evidence_sufficiency(
        ranked_candidates=[("a", 1.0), ("b", 0.2)],
        modalities_present=modalities,
        supporting_signal_count=1,
        contradiction_count=0,
        incident_exceedance=HEALTHY_EXCEEDANCE_THRESHOLD,
        score_is_calibrated=calibrated,
    )
    assert decision.status == expected


def test_quiet_metrics_with_calibrated_multimodal_score_is_flagged() -> None:
    top = {"service_id": "a", "score": 0.9, "summary": "s"}
    report = _investigate(
        {
            "available_modalities": ["metrics", "logs"],
            "ranked_candidates": [
                {"service_id": "a", "score": 0.9, "score_is_probability": True},
                {"service_id": "b", "score": 0.1, "score_is_probability": True},
            ],
            "logs": {"top_services": [top]},
            "incident_exceedance": 0.1,
        }
    )
    assert report["status"] == "SUPPORTED_HYPOTHESIS"
    assert any("conclusion_rests_on_logs_and_traces" in w for w in report["warnings"])


def test_missing_samples_are_not_read_as_zero() -> None:
    steady = np.full(40, 50.0) + np.tile([0.1, -0.1], 20)
    gappy = steady.copy()
    gappy[25:32] = np.nan
    assert _service_cusum(gappy, 20)[0] < 1.0  # reading gaps as 0 scored above 1000


@pytest.mark.parametrize(
    ("text", "incident", "issue"),
    [
        ("CPU reached 91.5 on payment", "inc", None),
        ("CPU reached 92 on db-cluster-99", "inc", None),  # rounded; digits in names ignored
        ("CPU reached 97.0 on payment", "inc", "unsupported_number:97.0"),
        ("CPU reached 91.5 on payment", "other", "incident_mismatch:ev1"),
    ],
)
def test_claims_must_match_the_cited_record(text: str, incident: str, issue: str | None) -> None:
    evidence = EvidenceItem(
        evidence_id="ev1",
        incident_id="inc",
        evidence_type="metric_anomaly",
        source_uri="m.csv",
        exact_locator="m.csv#payment",
        service_ids=["shop:payment"],
        summary="cpu peak=91.54",
    )
    claim = verify_claim(
        claim_id="c",
        claim_text=text,
        claim_kind="observation",
        cited_evidence_ids=["ev1"],
        evidence_index={"ev1": evidence},
        expected_incident_id=incident,
    )
    assert claim.supported is (issue is None)
    assert claim.issues == ([issue] if issue else [])


def test_quiet_calibrated_threshold_matches_published_calibration() -> None:
    path = Path(
        "experiments/evaluation/e12_offline_multimodal_no_fault_v1/calibration_summary.json"
    )
    cal = json.loads(path.read_text(encoding="utf-8"))
    assert cal["chosen_threshold_re2_alpha005_lgbm"] == QUIET_CALIBRATED_MIN_TOP_SCORE


def test_quiet_metrics_calibrated_multimodal_requires_high_confidence() -> None:
    low = evaluate_evidence_sufficiency(
        ranked_candidates=[("a", 0.55), ("b", 0.05)],
        modalities_present=["metrics", "logs", "traces"],
        supporting_signal_count=2,
        contradiction_count=0,
        incident_exceedance=0.20,
        score_is_calibrated=True,
    )
    assert low.status == "LOW_CONFIDENCE"
    assert low.reasons[0].startswith("quiet_metrics_calibrated_score_below_threshold:")

    high = evaluate_evidence_sufficiency(
        ranked_candidates=[("a", 0.85), ("b", 0.05)],
        modalities_present=["metrics", "logs", "traces"],
        supporting_signal_count=2,
        contradiction_count=0,
        incident_exceedance=0.20,
        score_is_calibrated=True,
    )
    assert high.status == "SUPPORTED_HYPOTHESIS"
