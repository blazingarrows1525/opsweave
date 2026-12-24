"""Unit tests for ADR-0013 dual-gate floor semantics (QUIET_CALIBRATED stays 0.746517)."""

from __future__ import annotations

from opsweave.agents.workflow import build_investigation_graph
from opsweave.verification.verifier import (
    KNN_GATED_V3_MIN_TOP_SCORE,
    QUIET_CALIBRATED_MIN_TOP_SCORE,
    TRI_BLEND_MIN_TOP_SCORE,
    recommended_min_top_score_for_model,
)


def test_adr0013_preserves_quiet_gate_and_raises_tri_blend_floor() -> None:
    assert QUIET_CALIBRATED_MIN_TOP_SCORE == 0.746517
    assert TRI_BLEND_MIN_TOP_SCORE == 0.4693
    assert KNN_GATED_V3_MIN_TOP_SCORE == 0.590887
    assert recommended_min_top_score_for_model("M5E_knn_gated_oof_v3_jsd_min10") == 0.590887
    assert recommended_min_top_score_for_model("M5C_tri_blend_oof_v2_jsd_min10") == 0.4693
    assert recommended_min_top_score_for_model("M5C_tri_blend_oof_v1") == 0.35
    assert recommended_min_top_score_for_model("E6_lgbm") == 0.35
    assert recommended_min_top_score_for_model(None) == 0.35


def test_workflow_dual_gate_behavior_noisy_and_quiet_windows() -> None:
    wf = build_investigation_graph()

    def _run(model_id: str, top_score: float, exceedance: float, tid: str) -> str:
        out = wf.invoke(
            {
                "investigation_id": f"inv:{tid}",
                "incident_id": f"RE2-OB:{tid}",
                "system_id": "ob",
                "enable_verifier": True,
                "signal_summary_input": {
                    "available_modalities": ["metrics", "logs"],
                    "incident_exceedance": exceedance,
                    "ranked_candidates": [
                        {
                            "service_id": "ob:cartservice",
                            "score": top_score,
                            "score_is_probability": True,
                            "model_id": model_id,
                        },
                        {
                            "service_id": "ob:frontend",
                            "score": 0.10,
                            "score_is_probability": True,
                            "model_id": model_id,
                        },
                    ],
                    "metrics": {"top_services": [{"service_id": "ob:cartservice", "score": 100.0}]},
                    "logs": {"top_services": [{"service_id": "ob:cartservice", "score": 0.4}]},
                },
            },
            config={"configurable": {"thread_id": tid}},
        )
        return str(out["report"]["status"])

    # Noisy window (>0.4120): 0.42 passes E6_lgbm (0.35) but abstains on v2 (0.4693)
    assert _run("E6_lgbm", 0.42, 0.60, "m19-noisy-lgb") == "SUPPORTED_HYPOTHESIS"
    assert (
        _run("M5C_tri_blend_oof_v2_jsd_min10", 0.42, 0.60, "m19-noisy-v2")
        == "INSUFFICIENT_EVIDENCE"
    )
    # Quiet window (<=0.4120): 0.60 MUST remain LOW_CONFIDENCE (quiet_thr=0.746517)
    assert _run("M5C_tri_blend_oof_v2_jsd_min10", 0.60, 0.05, "m19-quiet-v2") == "LOW_CONFIDENCE"
    assert (
        _run("M5E_knn_gated_oof_v3_jsd_min10", 0.52, 0.60, "m21-noisy-v3")
        == "INSUFFICIENT_EVIDENCE"
    )
    assert (
        _run("M5E_knn_gated_oof_v3_jsd_min10", 0.62, 0.60, "m21-pass-v3") == "SUPPORTED_HYPOTHESIS"
    )
    assert _run("M5E_knn_gated_oof_v3_jsd_min10", 0.62, 0.05, "m21-quiet-v3") == "LOW_CONFIDENCE"
