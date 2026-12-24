"""Unit tests for sparse-log JSD masking (ADR-0012), bundle selection, and advisory warnings."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from opsweave.agents.workflow import build_investigation_graph
from opsweave.api.service import OpsWeaveBackendService
from opsweave.logs.analyzer import analyze_case_logs
from opsweave.persistence.database import create_db_engine, init_schema, make_session_factory


def test_sparse_jsd_masked_by_default_and_configurable() -> None:
    inj = 1_705_354_000
    # Sparse window: 2 normal lines, 2 novel faulty lines -> raw JSD saturates at 1.0
    rows = [
        {"timestamp": inj - 2, "container_name": "cartservice", "message": "ok one"},
        {"timestamp": inj - 1, "container_name": "cartservice", "message": "ok two"},
        {"timestamp": inj + 1, "container_name": "cartservice", "message": "error boom one"},
        {"timestamp": inj + 2, "container_name": "cartservice", "message": "error boom two"},
    ]
    df = pd.DataFrame(rows)
    masked = analyze_case_logs(
        df,
        incident_id="RE2-SS:sparse",
        system_id="ss",
        inject_time_s=inj,
        use_drain3=False,
    )
    sf_m = masked.service_features.set_index("candidate_service_id")
    assert sf_m.loc["ss:cartservice", "log_template_jsd"] == 0.0
    assert sf_m.loc["ss:cartservice", "log_unseen_template_ratio"] == 1.0

    unmasked = analyze_case_logs(
        df,
        incident_id="RE2-SS:sparse",
        system_id="ss",
        inject_time_s=inj,
        use_drain3=False,
        min_jsd_window_count=0,
    )
    sf_u = unmasked.service_features.set_index("candidate_service_id")
    assert sf_u.loc["ss:cartservice", "log_template_jsd"] == 1.0


def test_advisory_modality_disagreement_warns_without_abstaining() -> None:
    wf = build_investigation_graph()
    out = wf.invoke(
        {
            "investigation_id": "inv:adv1",
            "incident_id": "RE2-OB:adv1",
            "system_id": "ob",
            "enable_verifier": True,
            "signal_summary_input": {
                "available_modalities": ["metrics", "logs"],
                "ranked_candidates": [
                    {"service_id": "ob:cartservice", "score": 0.91},
                    {"service_id": "ob:frontend", "score": 0.25},
                ],
                "metrics": {
                    "top_services": [
                        {"service_id": "ob:cartservice", "score": 25000.0, "summary": "CUSUM high"},
                        {"service_id": "ob:frontend", "score": 5000.0, "summary": "CUSUM low"},
                    ]
                },
                "logs": {
                    "top_services": [
                        {"service_id": "ob:frontend", "score": 0.82, "summary": "JSD high"},
                        {"service_id": "ob:cartservice", "score": 0.20, "summary": "JSD low"},
                    ]
                },
            },
        },
        config={"configurable": {"thread_id": "t-adv-1"}},
    )
    rep = out["report"]
    assert rep["status"] == "SUPPORTED_HYPOTHESIS"
    assert any(
        "ADR-0012" in w and "ob:cartservice" in w and "ob:frontend" in w for w in rep["warnings"]
    )


def test_advisory_modality_disagreement_silent_below_q99() -> None:
    wf = build_investigation_graph()
    out = wf.invoke(
        {
            "investigation_id": "inv:adv2",
            "incident_id": "RE2-OB:adv2",
            "system_id": "ob",
            "enable_verifier": True,
            "signal_summary_input": {
                "available_modalities": ["metrics", "logs"],
                "ranked_candidates": [
                    {"service_id": "ob:cartservice", "score": 0.91},
                    {"service_id": "ob:frontend", "score": 0.25},
                ],
                "metrics": {
                    "top_services": [
                        {"service_id": "ob:cartservice", "score": 1200.0, "summary": "mild"},
                    ]
                },
                "logs": {
                    "top_services": [
                        {"service_id": "ob:frontend", "score": 0.30, "summary": "mild"},
                    ]
                },
            },
        },
        config={"configurable": {"thread_id": "t-adv-2"}},
    )
    assert not any("ADR-0012" in w for w in out["report"]["warnings"])


def test_bundle_selector_prefers_v2_and_allows_pinning_v1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, ver in (
        ("m5_prod_v1", "M5C_tri_blend_oof_v1"),
        ("m5_prod_v2", "M5C_tri_blend_oof_v2_jsd_min10"),
    ):
        d = tmp_path / "artifacts" / name
        d.mkdir(parents=True)
        pd.DataFrame(
            [{"incident_id": "X:1", "candidate_service_id": "x:a", "prob_calibrated": 0.9}]
        ).to_parquet(d / "oof_predictions.parquet", index=False)
        (d / "manifest.json").write_text(json.dumps({"model_version": ver}), encoding="utf-8")

    eng = create_db_engine(f"sqlite:///{(tmp_path / 'b.db').as_posix()}")
    init_schema(eng)
    sf = make_session_factory(eng)
    monkeypatch.setenv("OPSWEAVE_POSTMORTEMS_DIR", str(tmp_path / "pm"))

    monkeypatch.setenv("OPSWEAVE_MODEL_BUNDLE", "auto")
    svc_auto = OpsWeaveBackendService(session_factory=sf, repo_root=tmp_path)
    assert svc_auto.system_status()["prod_ranker_version"] == "M5C_tri_blend_oof_v2_jsd_min10"

    monkeypatch.setenv("OPSWEAVE_MODEL_BUNDLE", "m5_prod_v1")
    svc_v1 = OpsWeaveBackendService(session_factory=sf, repo_root=tmp_path)
    assert svc_v1.system_status()["prod_ranker_version"] == "M5C_tri_blend_oof_v1"
    eng.dispose()
