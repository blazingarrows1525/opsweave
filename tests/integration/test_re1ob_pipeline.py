"""Integration tests executed when local RE1-OB raw/processed datasets exist."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest


@pytest.mark.integration
def test_re1ob_processed_lineage_and_zero_drops() -> None:
    lineage_path = Path("data/processed/rcaeval_re1ob/lineage.json")
    if not lineage_path.exists():
        pytest.skip("RE1-OB not yet downloaded/preprocessed locally")
    lineage = json.loads(lineage_path.read_text(encoding="utf-8"))
    assert lineage["incident_count"] + lineage["quarantined_count"] == 125
    incidents = pd.read_parquet("data/processed/rcaeval_re1ob/incidents.parquet")
    assert len(incidents) == lineage["incident_count"]
    services = pd.read_parquet("data/processed/rcaeval_re1ob/services.parquet")
    assert len(services) >= 10
    results_path = Path("experiments/metrics/re1ob_m0_m1_v1/results.json")
    if results_path.exists():
        results = json.loads(results_path.read_text(encoding="utf-8"))
        assert results["incident_count"] == len(incidents)
        assert (
            results["unsupervised_all_observed_entities"]["M1a_robust_zscore_mad"][
                "not_found_cases"
            ]
            == 0
        )
