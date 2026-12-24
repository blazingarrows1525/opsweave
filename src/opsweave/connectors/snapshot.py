"""Normalized, read-only telemetry snapshot shared by diff, verify, doctor, memory, and MCP."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class LogEvent(BaseModel):
    """One redacted log line."""

    time_s: float
    service: str
    level: str = ""
    message: str = ""
    source_ref: str = ""


class SpanEvent(BaseModel):
    """One normalized trace span."""

    time_s: float
    service: str
    duration_ms: float
    is_error: bool = False
    has_status_code: bool = True
    span_id: str = ""
    parent_span_id: str = ""
    source_ref: str = ""


class TelemetrySnapshot(BaseModel):
    """Windowed metrics, logs, and traces from files or live read-only endpoints."""

    system_id: str = "app"
    source_kind: Literal["file", "live", "mixed"] = "file"
    source_refs: list[str] = Field(default_factory=list)
    # Keyed as "<service>:<metric_name>" -> sorted (timestamp_s, value) samples.
    metrics: dict[str, list[tuple[float, float]]] = Field(default_factory=dict)
    logs: list[LogEvent] = Field(default_factory=list)
    spans: list[SpanEvent] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    redactions_applied: int = 0
    malformed_rows_skipped: int = 0

    def services(self) -> list[str]:
        found: set[str] = set()
        for key in self.metrics:
            found.add(key.split(":", 1)[0])
        for row in self.logs:
            found.add(row.service)
        for sp in self.spans:
            found.add(sp.service)
        return sorted(s for s in found if s)

    def modalities(self) -> list[str]:
        out: list[str] = []
        if self.metrics:
            out.append("metrics")
        if self.logs:
            out.append("logs")
        if self.spans:
            out.append("traces")
        return out
