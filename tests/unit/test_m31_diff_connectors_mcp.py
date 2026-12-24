"""Tests for live read-only connectors, opsweave diff, and stdio MCP server (Stage 1: B+C)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import httpx
import pytest

from opsweave.cli import main as cli_main
from opsweave.connectors.clients import fetch_live_snapshot, parse_timestamp_s
from opsweave.connectors.config import ConnectorConfig, load_connector_config
from opsweave.connectors.loaders import load_snapshot_from_files, split_snapshot_at
from opsweave.connectors.snapshot import LogEvent, SpanEvent, TelemetrySnapshot
from opsweave.diff.engine import compare_snapshots, render_diff_markdown
from opsweave.mcp.server import serve_stdio


def _healthy_snapshot(
    base_start: float = 1000.0, n: int = 30, step: float = 25.0
) -> TelemetrySnapshot:
    times = [base_start + i * step for i in range(n)]
    metrics = {
        "checkout:latency_ms": [(t, 20.0 + (i % 3) * 0.5) for i, t in enumerate(times)],
        "payment:latency_ms": [(t, 30.0 + (i % 2) * 0.4) for i, t in enumerate(times)],
    }
    logs = [
        LogEvent(time_s=times[i % n], service="checkout", level="info", message=f"ok req {i}")
        for i in range(30)
    ] + [
        LogEvent(time_s=times[i % n], service="payment", level="info", message=f"paid {i}")
        for i in range(30)
    ]
    spans = [
        SpanEvent(time_s=times[i % n], service="checkout", duration_ms=20.0 + (i % 3))
        for i in range(60)
    ] + [
        SpanEvent(time_s=times[i % n], service="payment", duration_ms=30.0 + (i % 2))
        for i in range(60)
    ]
    return TelemetrySnapshot(system_id="shop", metrics=metrics, logs=logs, spans=spans)


def test_connector_config_validates_scheme_and_hides_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="http://"):
        ConnectorConfig(prom_url="file:///etc/passwd")
    monkeypatch.setenv("OPSWEAVE_PROM_TOKEN", "super-secret-value")
    cfg = load_connector_config(prom_url="https://prom.example.com/")
    summary = cfg.safe_summary()
    assert summary["prom_url"] == "https://prom.example.com"
    assert summary["prom_token_set"] is True
    assert "super-secret-value" not in json.dumps(summary)


def test_live_connectors_mock_http_and_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_auth: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        if auth := request.headers.get("authorization"):
            seen_auth.append(auth)
        path = request.url.path
        if path == "/api/v1/query_range":
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "result": [
                            {
                                "metric": {"__name__": "http_latency", "service": "payment"},
                                "values": [[1000, "20"], [1030, "21"], [1060, "bad"]],
                            }
                        ]
                    },
                },
            )
        if path == "/loki/api/v1/query_range":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "result": [
                            {
                                "stream": {"service_name": "payment"},
                                "values": [
                                    [str(int(1000e9)), "\x1b[31merror token=abc123\x1b[0m"],
                                    ["not-a-ts", "bad line"],
                                ],
                            }
                        ]
                    }
                },
            )
        if path == "/api/search":
            return httpx.Response(200, json={"traces": [{"traceID": "t1"}]})
        if path == "/api/traces/t1":
            return httpx.Response(
                200,
                json={
                    "batches": [
                        {
                            "resource": {
                                "attributes": [
                                    {"key": "service.name", "value": {"stringValue": "payment"}}
                                ]
                            },
                            "scopeSpans": [
                                {
                                    "spans": [
                                        {
                                            "spanId": "s1",
                                            "startTimeUnixNano": int(1000e9),
                                            "endTimeUnixNano": int(1000.05e9),
                                            "status": {"code": 2},
                                        }
                                    ]
                                }
                            ],
                        }
                    ]
                },
            )
        if path == "/api/services":
            return httpx.Response(200, json={"data": ["cart"]})
        if path == "/api/traces":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "traceID": "j1",
                            "processes": {"p1": {"serviceName": "cart"}},
                            "spans": [
                                {
                                    "spanID": "js1",
                                    "processID": "p1",
                                    "startTime": int(1005e6),
                                    "duration": 25000,
                                    "tags": [{"key": "error", "value": False}],
                                }
                            ],
                        }
                    ]
                },
            )
        return httpx.Response(404)

    monkeypatch.setenv("OPSWEAVE_PROM_TOKEN", "tok-1")
    cfg = ConnectorConfig(
        system_id="prod",
        prom_url="https://prom.local",
        loki_url="https://loki.local",
        tempo_url="https://tempo.local",
        jaeger_url="https://jaeger.local",
    )
    snap = fetch_live_snapshot(
        cfg,
        start_s=1000.0,
        end_s=1600.0,
        transport=httpx.MockTransport(handler),
    )
    assert seen_auth == ["Bearer tok-1"]
    assert "payment:http_latency" in snap.metrics
    assert len(snap.logs) == 1
    assert "abc123" not in snap.logs[0].message
    assert "REDACTED" in snap.logs[0].message
    assert snap.redactions_applied >= 1
    assert snap.malformed_rows_skipped == 2
    assert {sp.service for sp in snap.spans} == {"cart", "payment"}
    assert any(sp.is_error for sp in snap.spans if sp.service == "payment")


def test_parse_timestamp_variants() -> None:
    assert abs(parse_timestamp_s(1730000000) - 1730000000.0) < 1e-6
    assert abs(parse_timestamp_s(1730000000000) - 1730000000.0) < 1e-6
    assert abs(parse_timestamp_s("2026-01-01T00:00:00Z") - 1767225600.0) < 1e-3


def test_diff_pass_regress_wait_and_hard_silence() -> None:
    before = _healthy_snapshot(base_start=1000.0, n=30, step=25.0)
    after_ok = _healthy_snapshot(base_start=2000.0, n=30, step=25.0)
    rep_ok = compare_snapshots(before, after_ok)
    assert rep_ok.verdict == "PASS"
    assert rep_ok.exit_code == 0
    assert rep_ok.is_causal is False

    # Short baseline strict mode -> WAIT
    short_b = _healthy_snapshot(base_start=1000.0, n=10, step=10.0)
    rep_wait = compare_snapshots(short_b, after_ok, strict_baseline=True)
    assert rep_wait.verdict == "WAIT"
    assert rep_wait.exit_code == 2

    # Empty -> WAIT
    rep_empty = compare_snapshots(TelemetrySnapshot(), TelemetrySnapshot())
    assert rep_empty.verdict == "WAIT"
    assert rep_empty.exit_code == 2

    # Metric + trace latency regression + disagreement (logs jump on checkout)
    after_reg = after_ok.model_copy(deep=True)
    after_reg.metrics["payment:latency_ms"] = [
        (t, 120.0 + (i % 2)) for i, (t, _) in enumerate(after_reg.metrics["payment:latency_ms"])
    ]
    after_reg.spans = [
        SpanEvent(
            time_s=sp.time_s,
            service=sp.service,
            duration_ms=140.0 if sp.service == "payment" else sp.duration_ms,
        )
        for sp in after_reg.spans
    ]
    after_reg.logs = [
        LogEvent(
            time_s=ev.time_s,
            service=ev.service,
            level="error" if ev.service == "checkout" else ev.level,
            message="connection timeout db" if ev.service == "checkout" else ev.message,
        )
        for ev in after_reg.logs
    ]
    rep_reg = compare_snapshots(before, after_reg)
    assert rep_reg.verdict == "REGRESS"
    assert rep_reg.exit_code == 1
    assert rep_reg.top_service == "payment"
    assert any("metrics_point_to=payment" in d for d in rep_reg.disagreements)
    assert all(len(e.sha256) == 64 for e in rep_reg.evidence)
    md = render_diff_markdown(rep_reg)
    assert "REGRESS" in md
    assert "Correlation is not causal certainty" in md

    # Hard-silent service detection (PodFailure pattern): payment spans vanish while peers stay
    after_silent = _healthy_snapshot(base_start=2000.0, n=30, step=25.0)
    after_silent.spans = [sp for sp in after_silent.spans if sp.service != "payment"]
    after_silent.spans += [
        SpanEvent(time_s=2000.0 + i, service="cart", duration_ms=15.0) for i in range(60)
    ]
    before_3 = before.model_copy(deep=True)
    before_3.spans += [
        SpanEvent(time_s=1000.0 + i, service="cart", duration_ms=15.0) for i in range(60)
    ]
    rep_silent = compare_snapshots(before_3, after_silent)
    assert rep_silent.verdict == "REGRESS"
    assert rep_silent.hard_silent_service == "payment"


def test_mcp_stdio_round_trip(tmp_path: Path) -> None:
    metrics_csv = tmp_path / "metrics.csv"
    rows = ["time,checkout_cpu,payment_cpu"]
    for i in range(20):
        rows.append(f"{1000 + i * 40},{10.0 + (i % 2)},{12.0 + (i % 2)}")
    for i in range(20):
        rows.append(f"{1800 + i * 40},{10.0 + (i % 2)},{90.0 + (i % 2)}")
    metrics_csv.write_text("\n".join(rows) + "\n", encoding="utf-8")

    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "opsweave_diff_window",
                "arguments": {"metrics": str(metrics_csv), "split_time": 1800},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "nonexistent_tool", "arguments": {}},
        },
        {"jsonrpc": "2.0", "id": 6, "method": "unknown/method"},
    ]
    stdin = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
    stdout = io.StringIO()
    assert serve_stdio(stdin=stdin, stdout=stdout) == 0
    replies = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
    assert len(replies) == 6
    assert replies[0]["result"]["protocolVersion"] == "2024-11-05"
    assert replies[1]["result"] == {}
    tool_names = {t["name"] for t in replies[2]["result"]["tools"]}
    assert {
        "opsweave_diff_window",
        "opsweave_check_silence",
        "opsweave_investigate_snapshot",
    } <= tool_names
    diff_out = json.loads(replies[3]["result"]["content"][0]["text"])
    assert diff_out["verdict"] == "REGRESS"
    assert diff_out["top_service"] == "payment"
    assert diff_out["is_causal"] is False
    assert replies[4]["error"]["code"] == -32602
    assert replies[5]["error"]["code"] == -32601


def test_cli_diff_on_quickstart_bundle(tmp_path: Path) -> None:
    snap = load_snapshot_from_files(
        system_id="shop",
        metrics_path=Path("examples/quickstart_incident/metrics.csv"),
        logs_path=Path("examples/quickstart_incident/logs.jsonl"),
        traces_path=Path("examples/quickstart_incident/traces.csv"),
    )
    b, a, cut = split_snapshot_at(snap, 1730000240.0)
    assert cut == 1730000240.0
    assert b.services() and a.services()

    out_json = tmp_path / "diff.json"
    with pytest.raises(SystemExit) as exc:
        cli_main(
            [
                "diff",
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
                "--out",
                str(out_json),
            ]
        )
    assert exc.value.code == 1
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["verdict"] == "REGRESS"
    assert data["is_causal"] is False


def test_cli_status_names_the_newest_bundle_on_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def status() -> dict[str, object]:
        with pytest.raises(SystemExit) as exc:
            cli_main(["status"])
        assert exc.value.code == 0
        report: dict[str, object] = json.loads(capsys.readouterr().out)
        return report

    # model weights are not in Git, so a fresh checkout has none
    monkeypatch.chdir(tmp_path)
    assert status()["opsweave_version"] == "0.6.0"
    assert status()["prod_bundle"] is None

    for version in ("v3", "v4"):
        bundle = tmp_path / "artifacts" / f"m5_prod_{version}"
        bundle.mkdir(parents=True)
        (bundle / "manifest.json").write_text("{}", encoding="utf-8")
    assert status()["prod_bundle"] == "m5_prod_v4"
