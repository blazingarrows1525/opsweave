"""Unit tests for M28 decoupled order/confidence gate and m5_prod_v4 bundle promotion."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from opsweave.api.service import OpsWeaveBackendService
from opsweave.common.security import sha256_file
from opsweave.persistence.database import create_db_engine, init_schema, make_session_factory
from opsweave.verification.verifier import (
    DECOUPLED_V4_CONF_MIN_TOP_SCORE,
    DECOUPLED_V4_MIN_TOP_SCORE,
    evaluate_evidence_sufficiency,
    recommended_min_top_score_for_model,
)


def test_decoupled_v4_threshold_and_gate_semantics() -> None:
    assert (
        recommended_min_top_score_for_model("M5F_decoupled_lambdarank_v4_jsd_min10")
        == DECOUPLED_V4_MIN_TOP_SCORE
    )
    # Ordering passes, confidence gate fails -> abstains with explicit reason.
    blocked = evaluate_evidence_sufficiency(
        ranked_candidates=[("a", 0.85), ("b", 0.10)],
        modalities_present=["metrics", "logs", "traces"],
        supporting_signal_count=2,
        contradiction_count=0,
        incident_exceedance=0.80,
        score_is_calibrated=True,
        min_top_score=DECOUPLED_V4_MIN_TOP_SCORE,
        confidence_candidates=[("a", 0.30), ("b", 0.25)],
        min_confidence_score=DECOUPLED_V4_CONF_MIN_TOP_SCORE,
    )
    assert blocked.status == "INSUFFICIENT_EVIDENCE"
    assert any(r.startswith("decoupled_confidence_gate:") for r in blocked.reasons)

    # Both pass -> SUPPORTED_HYPOTHESIS.
    passed = evaluate_evidence_sufficiency(
        ranked_candidates=[("a", 0.85), ("b", 0.10)],
        modalities_present=["metrics", "logs", "traces"],
        supporting_signal_count=2,
        contradiction_count=0,
        incident_exceedance=0.80,
        score_is_calibrated=True,
        min_top_score=DECOUPLED_V4_MIN_TOP_SCORE,
        confidence_candidates=[("a", 0.80), ("b", 0.15)],
        min_confidence_score=DECOUPLED_V4_CONF_MIN_TOP_SCORE,
    )
    assert passed.status == "SUPPORTED_HYPOTHESIS"
    assert passed.top_candidate_service_id == "a"


def test_bundle_selector_prefers_v4_over_v3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, ver in (
        ("m5_prod_v3", "M5E_knn_gated_oof_v3_jsd_min10"),
        ("m5_prod_v4", "M5F_decoupled_lambdarank_v4_jsd_min10"),
    ):
        d = tmp_path / "artifacts" / name
        d.mkdir(parents=True)
        pd.DataFrame(
            [
                {
                    "incident_id": "X:1",
                    "candidate_service_id": "x:a",
                    "prob_calibrated": 0.9,
                    "conf_prob_calibrated": 0.85,
                }
            ]
        ).to_parquet(d / "oof_predictions.parquet", index=False)
        (d / "manifest.json").write_text(
            json.dumps({"model_version": ver, "recommended_conf_min_top_score": 0.459535}),
            encoding="utf-8",
        )
    eng = create_db_engine(f"sqlite:///{(tmp_path / 'b4.db').as_posix()}")
    init_schema(eng)
    sf = make_session_factory(eng)
    monkeypatch.setenv("OPSWEAVE_POSTMORTEMS_DIR", str(tmp_path / "pm"))
    monkeypatch.setenv("OPSWEAVE_MODEL_BUNDLE", "auto")
    svc = OpsWeaveBackendService(session_factory=sf, repo_root=tmp_path)
    assert svc.system_status()["prod_ranker_version"] == "M5F_decoupled_lambdarank_v4_jsd_min10"
    eng.dispose()


def test_local_m5_prod_v4_manifest_hashes_if_present() -> None:
    v4 = Path("artifacts/m5_prod_v4")
    if not (v4 / "manifest.json").exists():
        pytest.skip("local gitignored artifacts/m5_prod_v4/ not present")
    man = json.loads((v4 / "manifest.json").read_text(encoding="utf-8"))
    assert man["model_version"] == "M5F_decoupled_lambdarank_v4_jsd_min10"
    assert len(man["order_features"]) == 78
    assert len(man["conf_features"]) == 85
    for fname, expected in man["artifact_sha256"].items():
        assert sha256_file(v4 / fname) == expected
