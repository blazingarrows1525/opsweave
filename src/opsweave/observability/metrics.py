"""Prometheus metrics for the OpsWeave API and investigation workflow (Section 16.1).

Labels are limited to route templates, methods, statuses and node names, so incident IDs,
service names and other telemetry content never become label values.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

_NODE_BUCKETS = (0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 30.0)


class AppMetrics:
    """One registry per app instance, so tests and multiple apps never share counters."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.http_requests = Counter(
            "opsweave_http_requests_total",
            "HTTP requests by route template.",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.http_latency = Histogram(
            "opsweave_http_request_duration_seconds",
            "HTTP request latency by route template.",
            ["method", "route"],
            registry=self.registry,
        )
        self.investigations = Counter(
            "opsweave_investigations_total",
            "Investigations by outcome status.",
            ["status"],
            registry=self.registry,
        )
        self.node_latency = Histogram(
            "opsweave_workflow_node_duration_seconds",
            "LangGraph node duration.",
            ["node"],
            buckets=_NODE_BUCKETS,
            registry=self.registry,
        )
        self.reviews = Counter(
            "opsweave_human_reviews_total",
            "Analyst review decisions.",
            ["decision"],
            registry=self.registry,
        )
        self.pending_reviews = Gauge(
            "opsweave_pending_reviews",
            "Investigations paused for analyst review.",
            registry=self.registry,
        )

    def observe_nodes(self, timings: Iterable[Mapping[str, Any]]) -> None:
        for t in timings:
            self.node_latency.labels(node=str(t["node"])).observe(float(t["duration_ms"]) / 1000)

    def render(self) -> bytes:
        return generate_latest(self.registry)
