"""Unit and Hypothesis property tests for timestamps, security, and column parsing."""

from __future__ import annotations

from datetime import UTC

import pytest
from hypothesis import given
from hypothesis import strategies as st

from opsweave.common.security import (
    classify_service_type,
    make_service_id,
    normalise_service_name,
)
from opsweave.common.timestamps import (
    detect_unix_time_unit,
    unix_series_to_utc_ns,
    unix_to_utc_datetime,
)
from opsweave.ingestion.rcaeval.validator import split_metric_column


@pytest.mark.parametrize(
    ("raw", "expected_unit"),
    [
        (1_685_202_688, "unix_s"),
        (1_685_202_688_000, "unix_ms"),
        (1_685_202_688_000_000, "unix_us"),
        (1_685_202_688_000_000_000, "unix_ns"),
    ],
)
def test_detect_and_convert_unix_units(raw: int, expected_unit: str) -> None:
    assert detect_unix_time_unit(raw) == expected_unit
    dt = unix_to_utc_datetime(raw, expected_unit=expected_unit)  # type: ignore[arg-type]
    assert dt.tzinfo == UTC
    assert dt.year == 2023


def test_reject_invalid_timestamps() -> None:
    with pytest.raises(ValueError, match="2000-2100"):
        detect_unix_time_unit(12345)
    with pytest.raises(ValueError, match="Boolean"):
        detect_unix_time_unit(True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Expected time unit"):
        unix_to_utc_datetime(1_685_202_688, expected_unit="unix_ms")


@given(ts=st.integers(min_value=946_684_800, max_value=4_102_444_799))
def test_property_roundtrip_seconds_to_ns(ts: int) -> None:
    assert detect_unix_time_unit(ts) == "unix_s"
    ns_list = unix_series_to_utc_ns([ts, ts + 1])
    assert ns_list[1] - ns_list[0] == 1_000_000_000


def test_service_normalisation_and_column_split() -> None:
    assert normalise_service_name("Frontend-External") == "frontend-external"
    assert make_service_id("OB", "PassthroughCluster") == "ob:passthroughcluster"
    assert classify_service_type("PassthroughCluster") == "ingress_proxy"
    assert classify_service_type("redis") == "datastore"
    assert classify_service_type("adservice") == "microservice"
    assert split_metric_column("adservice_cpu") == ("adservice", "cpu")
    assert split_metric_column("ts-order-service_cpu_usage") == ("ts-order-service", "cpu_usage")
    with pytest.raises(ValueError, match="delimiter"):
        split_metric_column("badcolumn")
    with pytest.raises(ValueError, match="empty"):
        split_metric_column("_cpu")
