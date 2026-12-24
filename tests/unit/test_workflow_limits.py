"""Unit tests for workflow node timeouts and cooperative cancellation."""

from __future__ import annotations

import threading
import time
from typing import Any

from opsweave.agents.workflow import build_investigation_graph
from opsweave.llm.provider import HypothesisSynthesizer


class _SlowSynthesizer(HypothesisSynthesizer):
    def synthesize(self, **kwargs: Any) -> dict[str, Any]:
        time.sleep(0.4)
        return {
            "summary_text": "slow",
            "claims": [],
            "read_only_next_checks": [],
            "provider_name": "slow",
            "model_id": "slow_v1",
        }


def test_cooperative_cancellation_records_error_and_abstains() -> None:
    cancel = threading.Event()
    cancel.set()
    graph = build_investigation_graph(cancel_event=cancel)
    out = graph.invoke(
        {
            "investigation_id": "inv-cancel",
            "incident_id": "inc-cancel",
            "system_id": "demo",
            "signal_summary_input": {"available_modalities": [], "ranked_candidates": []},
        },
        config={"configurable": {"thread_id": "inv-cancel"}},
    )
    assert any(e.startswith("node_cancelled:") for e in out["report"]["errors"])
    assert out["report"]["status"] == "DATA_QUALITY_FAILURE"


def test_node_timeout_fails_closed() -> None:
    graph = build_investigation_graph(synthesizer=_SlowSynthesizer(), node_timeout_s=0.05)
    out = graph.invoke(
        {
            "investigation_id": "inv-to",
            "incident_id": "inc-to",
            "system_id": "demo",
            "signal_summary_input": {
                "available_modalities": ["metrics"],
                "ranked_candidates": [{"service_id": "demo:svc", "score": 0.9}],
            },
        },
        config={"configurable": {"thread_id": "inv-to"}},
    )
    assert any(e.startswith("node_timeout:hypothesis_builder:") for e in out["report"]["errors"])
    assert out["report"]["status"] == "DATA_QUALITY_FAILURE"
