"""Unit tests for M26 invariant relative features and Platt-calibrated LambdaRank."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from opsweave.config.settings import EvaluationConfig
from opsweave.fusion.invariant_ranker import (
    RAW_SCALE_COLS,
    REL_FEATURE_COLS,
    PlattCalibratedRanker,
    add_invariant_relative_features,
    invariant_feature_names,
)
from opsweave.fusion.multimodal_runner import _feature_groups


def test_invariant_feature_names_and_routing() -> None:
    base = [
        *sorted(RAW_SCALE_COLS),
        "cusum_max",
        "log_template_jsd",
        "log_err_rate_delta",
        "log_unseen_template_ratio",
        "trace_self_p95_log_ratio",
        "trace_self_rz_peak",
        "trace_error_rate_delta",
        "trace_leaf_error_ratio",
        "trace_slowest_span_share",
        "has_logs",
        "has_traces",
    ]
    inv = invariant_feature_names(base)
    assert not (set(inv) & RAW_SCALE_COLS)
    assert set(REL_FEATURE_COLS) <= set(inv)
    groups = _feature_groups(inv)
    assert "log_template_jsd_rel_max" in groups["E2_logs_only"]
    assert "trace_self_rz_peak_rank_pct" in groups["E3_traces_only"]


def test_relative_features_zero_out_when_modality_absent() -> None:
    df = pd.DataFrame(
        {
            "incident_id": ["a", "a", "b", "b"],
            "candidate_service_id": ["s1", "s2", "s1", "s2"],
            "has_logs": [1.0, 1.0, 0.0, 0.0],
            "has_traces": [1.0, 1.0, 0.0, 0.0],
            "log_norm_count": [100.0, 100.0, 0.0, 0.0],
            "log_fault_count": [100.0, 0.0, 0.0, 0.0],
            "trace_norm_spans": [100.0, 100.0, 0.0, 0.0],
            "trace_fault_spans": [100.0, 0.0, 0.0, 0.0],
            "log_template_jsd": [0.2, 0.8, 0.5, 0.5],
            "trace_self_rz_peak": [1.0, 4.0, 2.0, 2.0],
        }
    )
    out = add_invariant_relative_features(df)
    assert out.loc[1, "log_template_jsd_rel_max"] == 1.0
    assert out.loc[0, "log_template_jsd_rel_max"] == 0.25
    assert out.loc[1, "trace_self_rz_peak_rank_pct"] == 1.0
    assert out.loc[2, "log_template_jsd_rel_max"] == 0.0
    assert out.loc[2, "trace_self_rz_peak_rank_pct"] == 0.0


def test_platt_calibrated_ranker_fits_and_scores_bounded() -> None:
    rng = np.random.default_rng(7)
    rows = []
    for i in range(9):
        for j in range(5):
            y = 1 if j == 0 else 0
            rows.append(
                {
                    "incident_id": f"inc_{i}",
                    "_group": f"g_{i % 3}",
                    "_label": y,
                    "f1": float(rng.normal(2.0 if y else 0.0, 0.5)),
                    "f2": float(rng.normal(1.0 if y else 0.0, 0.5)),
                }
            )
    df = pd.DataFrame(rows)
    cfg = EvaluationConfig(
        experiment_id="test",
        data_config=Path("configs/data/rcaeval_re2ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob"),
        output_dir=Path("experiments"),
        artifacts_dir=Path("artifacts"),
        cv_folds=3,
        random_seed=42,
    )
    ranker = PlattCalibratedRanker.fit(df, ["f1", "f2"], cfg)
    probs = ranker.predict_proba(df[["f1", "f2"]].to_numpy())
    assert probs.shape == (len(df),)
    assert np.all((probs >= 0.0) & (probs <= 1.0))
