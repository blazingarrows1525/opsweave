"""Tests for opsweave verify postmortem & AI-claim truth gate (Stage 2: A+C)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from opsweave.cli import main as cli_main
from opsweave.connectors.snapshot import LogEvent, SpanEvent, TelemetrySnapshot
from opsweave.mcp.server import serve_stdio
from opsweave.verify.checker import render_verify_markdown, verify_draft_against_snapshots


def _pair() -> tuple[TelemetrySnapshot, TelemetrySnapshot]:
    times_b = [1000.0 + i * 30.0 for i in range(25)]
    times_a = [2000.0 + i * 30.0 for i in range(25)]
    before = TelemetrySnapshot(
        system_id="shop",
        metrics={
            "payment:latency_ms": [(t, 50.0 + (i % 2)) for i, t in enumerate(times_b)],
            "checkout:latency_ms": [(t, 20.0 + (i % 2)) for i, t in enumerate(times_b)],
        },
        logs=[
            LogEvent(time_s=times_b[i % 25], service="payment", level="info", message="ok")
            for i in range(20)
        ]
        + [
            LogEvent(time_s=times_b[i % 25], service="checkout", level="info", message="ok")
            for i in range(20)
        ],
        spans=[
            SpanEvent(time_s=times_b[i % 25], service="payment", duration_ms=50.0)
            for i in range(60)
        ]
        + [
            SpanEvent(time_s=times_b[i % 25], service="checkout", duration_ms=20.0)
            for i in range(60)
        ]
        + [SpanEvent(time_s=times_b[i % 25], service="cart", duration_ms=15.0) for i in range(60)],
    )
    after = TelemetrySnapshot(
        system_id="shop",
        metrics={
            "payment:latency_ms": [(t, 80.0 + (i % 2)) for i, t in enumerate(times_a)],
            "checkout:latency_ms": [(t, 20.0 + (i % 2)) for i, t in enumerate(times_a)],
        },
        logs=[
            LogEvent(time_s=times_a[i % 25], service="payment", level="error", message="timeout")
            for i in range(10)
        ]
        + [
            LogEvent(time_s=times_a[i % 25], service="payment", level="info", message="ok")
            for i in range(10)
        ]
        + [
            LogEvent(time_s=times_a[i % 25], service="checkout", level="info", message="ok")
            for i in range(20)
        ],
        spans=[
            SpanEvent(time_s=times_a[i % 25], service="payment", duration_ms=80.0)
            for i in range(60)
        ]
        + [
            SpanEvent(time_s=times_a[i % 25], service="checkout", duration_ms=20.0)
            for i in range(60)
        ]
        + [SpanEvent(time_s=times_a[i % 25], service="cart", duration_ms=15.0) for i in range(60)],
    )
    return before, after


def test_verify_catches_wrong_number_and_causal_overclaim() -> None:
    before, after = _pair()
    draft = """# Postmortem
The outage was caused by payment after latency jumped 4x and p95 hit 450ms.
Error rate rose to 50% on payment.
"""
    rep = verify_draft_against_snapshots(draft, before, after)
    assert rep.verdict == "BLOCKED"
    assert rep.exit_code == 1
    kinds = {f.kind for f in rep.findings}
    assert "NUMERIC_CONTRADICTION" in kinds
    assert "CAUSAL_OVERCLAIM" in kinds
    assert rep.is_causal is False
    md = render_verify_markdown(rep)
    assert "Correlation is not causal certainty" in md


def test_verify_passes_hedged_accurate_report() -> None:
    before, after = _pair()
    draft = """# Summary
Correlation is not causal certainty. As a hypothesis consistent with telemetry,
payment latency rose roughly 1.6x (to 80ms) and error rate reached 50%.
"""
    rep = verify_draft_against_snapshots(draft, before, after)
    assert rep.verdict == "PASS"
    assert rep.exit_code == 0
    assert not any(f.severity in ("HIGH", "MEDIUM") for f in rep.findings)


def test_verify_catches_silent_service_blind_spot_and_omission() -> None:
    before, after = _pair()
    after.spans = [sp for sp in after.spans if sp.service != "payment"]
    # Draft falsely claims payment had no errors
    rep_false = verify_draft_against_snapshots(
        "payment looked healthy with no errors.", before, after
    )
    assert rep_false.verdict == "BLOCKED"
    assert any(f.kind == "SILENT_SERVICE_BLIND_SPOT" for f in rep_false.findings)
    # Draft omits payment completely
    rep_omit = verify_draft_against_snapshots("checkout and cart stayed stable.", before, after)
    assert rep_omit.verdict == "BLOCKED"
    assert any(
        f.kind == "SILENT_SERVICE_BLIND_SPOT" and f.service == "payment" for f in rep_omit.findings
    )


def test_verify_cli_and_mcp_tool(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    draft_file = tmp_path / "postmortem.md"
    draft_file.write_text(
        "The incident was caused by payment after latency spiked 10x.\n", encoding="utf-8"
    )
    with pytest.raises(SystemExit) as exc:
        cli_main(
            [
                "verify",
                "--draft",
                str(draft_file),
                "--system-id",
                "shop",
                "--metrics",
                "examples/quickstart_incident/metrics.csv",
                "--logs",
                "examples/quickstart_incident/logs.jsonl",
                "--traces",
                "examples/quickstart_incident/traces.csv",
                "--split-time",
                "1730000240",
                "--format",
                "json",
            ]
        )
    assert exc.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out["verdict"] == "BLOCKED"
    assert out["is_causal"] is False

    reqs = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "opsweave_verify_report",
                "arguments": {
                    "draft_path": str(draft_file),
                    "metrics": "examples/quickstart_incident/metrics.csv",
                    "split_time": 1730000240,
                },
            },
        }
    ]
    stdout = io.StringIO()
    assert serve_stdio(stdin=io.StringIO(json.dumps(reqs[0]) + "\n"), stdout=stdout) == 0
    reply = json.loads(stdout.getvalue())
    payload = json.loads(reply["result"]["content"][0]["text"])
    assert payload["verdict"] == "BLOCKED"
    assert payload["is_causal"] is False
