"""Strict epoch timestamp unit detection and UTC normalisation."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

TimeUnit = Literal["unix_s", "unix_ms", "unix_us", "unix_ns"]

# Plausible wall-clock bounds: 2000-01-01 to 2100-01-01 in seconds
_MIN_UNIX_S = 946_684_800
_MAX_UNIX_S = 4_102_444_800

_UNIT_DIVISORS: dict[TimeUnit, int] = {
    "unix_s": 1,
    "unix_ms": 1_000,
    "unix_us": 1_000_000,
    "unix_ns": 1_000_000_000,
}


def detect_unix_time_unit(value: int) -> TimeUnit:
    """Detect integer epoch timestamp unit from plausible 2000-2100 UTC bounds.

    Raises ValueError if the value does not fall in any recognised epoch unit range.
    """
    if isinstance(value, bool):
        msg = "Boolean value is not a valid epoch timestamp"
        raise ValueError(msg)
    for unit, divisor in _UNIT_DIVISORS.items():
        if _MIN_UNIX_S * divisor <= value <= _MAX_UNIX_S * divisor:
            return unit
    msg = f"Timestamp {value} does not fall in 2000-2100 UTC for s/ms/us/ns"
    raise ValueError(msg)


def unix_to_utc_datetime(value: int, expected_unit: TimeUnit | None = None) -> datetime:
    """Convert an integer epoch timestamp to timezone-aware UTC datetime."""
    detected = detect_unix_time_unit(value)
    if expected_unit is not None and detected != expected_unit:
        msg = f"Expected time unit {expected_unit} but detected {detected} for value {value}"
        raise ValueError(msg)
    seconds = value / _UNIT_DIVISORS[detected]
    return datetime.fromtimestamp(seconds, tz=UTC)


def unix_series_to_utc_ns(values: list[int], expected_unit: TimeUnit | None = None) -> list[int]:
    """Validate and convert integer epoch values to UTC epoch nanoseconds."""
    if not values:
        return []
    unit = expected_unit or detect_unix_time_unit(values[0])
    divisor = _UNIT_DIVISORS[unit]
    scale_to_ns = 1_000_000_000 // divisor
    min_bound = _MIN_UNIX_S * divisor
    max_bound = _MAX_UNIX_S * divisor
    out: list[int] = []
    for raw in values:
        if not (min_bound <= raw <= max_bound):
            msg = f"Inconsistent timestamp {raw} for unit {unit}"
            raise ValueError(msg)
        out.append(int(raw) * scale_to_ns)
    return out
