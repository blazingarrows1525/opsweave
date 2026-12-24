"""Tests for git-native memory, zero-torch self-calibration, and new read-only API endpoints."""

from __future__ import annotations

import io
import json
from pathlib import Path

from fastapi.testclient import TestClient

from opsweave.api.app import create_app
from opsweave.calibrate.local import (
    calibrate_from_healthy_pairs,
    load_calibration,
    save_calibration,
)
from opsweave.connectors.snapshot import LogEvent, SpanEvent, TelemetrySnapshot
from opsweave.diff.engine import compare_snapshots
from opsweave.mcp.server import serve_stdio
from opsweave.memory.store import (
    find_similar_incidents,
    save_memory_record,
    symptoms_from_diff,
)


def _pair(lat_after: float = 20.0) -> tuple[TelemetrySnapshot, TelemetrySnapshot]:
    tb = [1000.0 + i * 30.0 for i in range(25)]
    ta = [2000.0 + i * 30.0 for i in range(25)]
    b = TelemetrySnapshot(
        system_id="shop",
        metrics={"checkout:latency": [(t, 20.0 + (i % 2) * 0.5) for i, t in enumerate(tb)]},
        logs=[
            LogEvent(time_s=tb[i % 25], service="checkout", level="info", message="ok")
            for i in range(20)
        ],
        spans=[
            SpanEvent(time_s=tb[i % 25], service="checkout", duration_ms=20.0) for i in range(40)
        ],
    )
    a = TelemetrySnapshot(
        system_id="shop",
        metrics={"checkout:latency": [(t, lat_after + (i % 2) * 0.5) for i, t in enumerate(ta)]},
        logs=[
            LogEvent(
                time_s=ta[i % 25],
                service="checkout",
                level="error" if lat_after > 40.0 and i < 10 else "info",
                message="timeout db" if lat_after > 40.0 and i < 10 else "ok",
            )
            for i in range(20)
        ],
        spans=[
            SpanEvent(time_s=ta[i % 25], service="checkout", duration_ms=lat_after)
            for i in range(40)
        ],
    )
    return b, a


def test_git_native_memory_matches_by_symptom_across_services(tmp_path: Path) -> None:
    store = tmp_path / "incidents"
    b1, a1 = _pair(lat_after=80.0)
    syms1 = symptoms_from_diff(compare_snapshots(b1, a1))
    rec = save_memory_record(
        store,
        incident_id="INC-412",
        symptoms=syms1,
        summary="Thread pool exhausted token=secret123",
        fault_label="pool_exhaustion",
        fix_ref="PR #412",
        service_role="checkout",
    )
    assert "secret123" not in rec.summary
    assert "REDACTED" in rec.summary
    assert Path(rec.path or "").exists()

    # Different service name, identical symptom signature -> perfect score!
    b2 = b1.model_copy(deep=True)
    a2 = a1.model_copy(deep=True)
    b2.metrics = {"billing:latency": b2.metrics["checkout:latency"]}
    a2.metrics = {"billing:latency": a2.metrics["checkout:latency"]}
    b2.logs = [ev.model_copy(update={"service": "billing"}) for ev in b2.logs]
    a2.logs = [ev.model_copy(update={"service": "billing"}) for ev in a2.logs]
    b2.spans = [sp.model_copy(update={"service": "billing"}) for sp in b2.spans]
    a2.spans = [sp.model_copy(update={"service": "billing"}) for sp in a2.spans]
    syms2 = symptoms_from_diff(compare_snapshots(b2, a2))

    report = find_similar_incidents(store, syms2, top_k=3)
    assert report.is_causal is False
    assert report.matches[0].incident_id == "INC-412"
    assert report.matches[0].score == 1.0
    assert report.matches[0].fix_ref == "PR #412"

    # MCP round-trip
    req = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "opsweave_find_similar",
            "arguments": {"memory_dir": str(store), "symptoms": syms2},
        },
    }
    stdout = io.StringIO()
    assert serve_stdio(stdin=io.StringIO(json.dumps(req) + "\n"), stdout=stdout) == 0
    payload = json.loads(json.loads(stdout.getvalue())["result"]["content"][0]["text"])
    assert payload["matches"][0]["incident_id"] == "INC-412"


def test_local_healthy_calibration_round_trip(tmp_path: Path) -> None:
    pairs = [_pair(lat_after=20.0 + (i % 2) * 0.2) for i in range(5)]
    bundle = calibrate_from_healthy_pairs(pairs, alpha=0.05, dataset_source="unit_healthy")
    assert bundle.n_windows == 5
    assert bundle.low_sample_warning is True
    assert bundle.exceedance_threshold >= 0.05
    p = save_calibration(bundle, tmp_path / "calibration.json")
    loaded = load_calibration(p)
    assert loaded.sha256 == bundle.sha256


def test_new_readonly_api_endpoints(tmp_path: Path) -> None:
    app = create_app(database_url=f"sqlite:///{tmp_path / 'ops.db'}", seed_on_startup=False)
    client = TestClient(app)
    b, a = _pair(lat_after=80.0)

    r_diff = client.post("/api/v1/diff", json={"before": b.model_dump(), "after": a.model_dump()})
    assert r_diff.status_code == 200
    assert r_diff.json()["verdict"] == "REGRESS"
    assert r_diff.json()["is_causal"] is False

    r_ver = client.post(
        "/api/v1/verify",
        json={
            "draft": "checkout was caused by latency jumping 10x.",
            "before": b.model_dump(),
            "after": a.model_dump(),
        },
    )
    assert r_ver.status_code == 200
    assert r_ver.json()["verdict"] == "BLOCKED"

    r_doc = client.post("/api/v1/doctor", json={"snapshot": b.model_dump()})
    assert r_doc.status_code == 200
    assert "health_score" in r_doc.json()
