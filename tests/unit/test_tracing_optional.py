"""Unit tests for optional OpenTelemetry node tracing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from opsweave.agents.workflow import build_investigation_graph
from opsweave.observability.tracing import get_default_tracer, node_span


@dataclass
class _FakeSpan:
    name: str
    attrs: dict[str, Any] = field(default_factory=dict)
    exceptions: list[str] = field(default_factory=list)

    def __enter__(self) -> _FakeSpan:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def set_attribute(self, key: str, value: Any) -> None:
        self.attrs[key] = value

    def record_exception(self, exception: BaseException) -> None:
        self.exceptions.append(type(exception).__name__)


class _FakeTracer:
    def __init__(self) -> None:
        self.spans: list[_FakeSpan] = []

    def start_as_current_span(self, name: str) -> _FakeSpan:
        sp = _FakeSpan(name=name)
        self.spans.append(sp)
        return sp


def test_default_tracer_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPSWEAVE_OTEL_ENABLED", raising=False)
    assert get_default_tracer() is None


def test_workflow_emits_bounded_non_pii_node_spans() -> None:
    tracer = _FakeTracer()
    graph = build_investigation_graph(tracer=tracer)
    out = graph.invoke(
        {
            "investigation_id": "inv-tr-1",
            "incident_id": "inc-tr-1",
            "system_id": "demo",
            "signal_summary_input": {"available_modalities": [], "ranked_candidates": []},
        },
        config={"configurable": {"thread_id": "inv-tr-1"}},
    )
    assert out is not None
    names = [s.name for s in tracer.spans]
    assert "opsweave.node.intake_validate" in names
    assert "opsweave.node.sufficiency_gate" in names
    assert all(s.attrs.get("opsweave.graph_version") for s in tracer.spans)
    assert all("opsweave.status" in s.attrs for s in tracer.spans)


def test_node_span_records_exceptions() -> None:
    tracer = _FakeTracer()
    with pytest.raises(RuntimeError), node_span(tracer, "boom", graph_version="vtest"):
        raise RuntimeError("boom")
    assert tracer.spans[0].exceptions == ["RuntimeError"]
    assert tracer.spans[0].attrs["opsweave.status"] == "error"
