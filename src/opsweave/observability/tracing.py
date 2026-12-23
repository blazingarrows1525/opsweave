"""Optional OpenTelemetry span tracing for OpsWeave workflow nodes.

Zero mandatory dependencies: when ``OPSWEAVE_OTEL_ENABLED`` is false or ``opentelemetry-api``
is not installed, tracing degrades cleanly to a zero-overhead no-op context manager.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol


class SpanLike(Protocol):
    def set_attribute(self, key: str, value: Any) -> Any: ...
    def record_exception(self, exception: BaseException) -> Any: ...


class TracerLike(Protocol):
    def start_as_current_span(self, name: str) -> Any: ...


def get_default_tracer() -> TracerLike | None:
    """Return an OpenTelemetry tracer only when explicitly enabled and installed."""
    if os.getenv("OPSWEAVE_OTEL_ENABLED", "false").strip().lower() != "true":
        return None
    try:
        from opentelemetry import trace  # type: ignore[import-not-found,unused-ignore]

        return trace.get_tracer("opsweave.workflow")  # type: ignore[no-any-return,unused-ignore]
    except Exception:
        return None


@contextmanager
def node_span(
    tracer: TracerLike | None,
    node_name: str,
    *,
    graph_version: str,
) -> Iterator[SpanLike | None]:
    """Wrap a workflow node execution in an optional OTel span with non-PII attributes."""
    if tracer is None:
        yield None
        return
    with tracer.start_as_current_span(f"opsweave.node.{node_name}") as span:
        try:
            span.set_attribute("opsweave.node", node_name)
            span.set_attribute("opsweave.graph_version", graph_version)
            yield span
        except BaseException as exc:
            span.record_exception(exc)
            span.set_attribute("opsweave.status", "error")
            raise
