"""Contract tests for canonical schemas, validator quarantine, and path security."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError

from opsweave.common.security import ensure_within_directory, safe_join
from opsweave.ingestion.rcaeval.validator import validate_case_directory
from opsweave.schemas.canonical import IncidentCase


def test_path_traversal_rejected(tmp_path: Path) -> None:
    base = tmp_path / "raw"
    base.mkdir()
    with pytest.raises(ValueError, match="Unsafe relative path"):
        safe_join(base, "..", "secret.txt")
    with pytest.raises(ValueError, match="Unsafe relative path"):
        safe_join(base, str(tmp_path / "abs.txt"))
    with pytest.raises(ValueError, match="Path traversal"):
        ensure_within_directory(base, tmp_path / "outside.txt")
    ok = safe_join(base, "re1ob_case_1", "metrics.parquet")
    assert ok.parent.parent == base.resolve()


def test_incident_window_validation_contract() -> None:
    with pytest.raises(ValidationError, match="incident_end_utc"):
        IncidentCase(
            incident_id="X:1",
            source_dataset="X",
            source_case_id="1",
            system_id="ob",
            incident_start_utc=datetime(2023, 5, 27, 12, 10, tzinfo=UTC),
            incident_end_utc=datetime(2023, 5, 27, 12, 0, tzinfo=UTC),
            available_modalities=["metrics"],
            source_manifest_id="m1",
            split_group_event="e",
            split_group_fault="f",
            split_group_service="s",
        )


def test_validator_quarantines_bad_cases_without_silent_drops(tmp_path: Path) -> None:
    bad_dir = tmp_path / "re1ob_bad_1"
    bad_dir.mkdir()
    (bad_dir / "inject_time.txt").write_text("not_a_timestamp", encoding="utf-8")
    pd.DataFrame({"time": [1_685_200_588, 1_685_200_589], "badcol": [1.0, 2.0]}).to_parquet(
        bad_dir / "metrics.parquet", index=False
    )
    report = validate_case_directory(bad_dir, "RE1-OB", "ob")
    assert report.status == "quarantined"
    assert report.invalid_timestamp_count == 1
    assert report.unparseable_column_count == 1
