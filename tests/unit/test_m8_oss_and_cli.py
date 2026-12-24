"""Unit tests for M8 BYO-telemetry adapter, Alertmanager webhook, CLI, SBOM, and GAT adjacency."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from opsweave.api.app import create_app
from opsweave.api.webhooks import AlertmanagerWebhookPayload, parse_alertmanager_incidents
from opsweave.cli import main as cli_main
from opsweave.fusion.graph_attention import _build_incident_adjacency
from opsweave.ingestion.generic.adapter import build_signal_input_from_files


def test_generic_adapter_on_quickstart_incident() -> None:
    base = Path("examples/quickstart_incident")
    sig = build_signal_input_from_files(
        incident_id="DEMO:1",
        metrics_path=base / "metrics.csv",
        logs_path=base / "logs.jsonl",
        traces_path=base / "traces.csv",
        alert_time=1730000240.0,
        system_id="shop",
    )
    assert set(sig["available_modalities"]) == {"metrics", "logs", "traces"}
    assert sig["ranked_candidates"][0]["service_id"] == "shop:payment"
    assert len(sig["dependency_edges"]) >= 2


def test_metrics_with_a_service_column_give_the_same_signals(tmp_path: Path) -> None:
    wide_path = Path("examples/quickstart_incident/metrics.csv")
    wide = pd.read_csv(wide_path)
    long = pd.DataFrame(
        [
            {
                "time": row["time"],
                "service": svc,
                "cpu": row[f"{svc}_cpu"],
                "latency_ms": row.get(f"{svc}_latency_ms"),
                "host": "node-1",
            }
            for _, row in wide.iterrows()
            for svc in ("payment", "checkout", "frontend", "cart")
        ]
    )
    long_path = tmp_path / "long.csv"
    long.to_csv(long_path, index=False)

    from_wide, from_long = (
        build_signal_input_from_files(
            incident_id="i", metrics_path=p, alert_time=1730000240.0, system_id="shop"
        )
        for p in (wide_path, long_path)
    )
    assert from_long["ranked_candidates"] == from_wide["ranked_candidates"]
    assert from_long["incident_exceedance"] == from_wide["incident_exceedance"]


@pytest.mark.parametrize("text", ["this is not a table", "service,cpu\npayment,0.9\n"])
def test_metrics_that_are_no_table_are_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "metrics.csv"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="not a table OpsWeave can read"):
        build_signal_input_from_files(incident_id="i", metrics_path=path)


@pytest.mark.parametrize("text", ["time\n1\n2\n", "time,service,host\n1,payment,node-1\n"])
def test_export_without_metrics_is_a_missing_signal(tmp_path: Path, text: str) -> None:
    path = tmp_path / "metrics.csv"
    path.write_text(text, encoding="utf-8")
    sig = build_signal_input_from_files(incident_id="i", metrics_path=path)
    assert sig["available_modalities"] == []
    assert sig["ranked_candidates"] == []


def test_alertmanager_webhook_dedup_and_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = AlertmanagerWebhookPayload.model_validate(
        {
            "version": "4",
            "status": "firing",
            "receiver": "opsweave",
            "alerts": [
                {
                    "status": "firing",
                    "fingerprint": "fp123",
                    "labels": {
                        "alertname": "HighLatency",
                        "service": "checkout",
                        "namespace": "ob",
                    },
                    "annotations": {"summary": "p99 > 2s"},
                },
                {
                    "status": "firing",
                    "fingerprint": "fp123",
                    "labels": {
                        "alertname": "HighLatency",
                        "service": "checkout",
                        "namespace": "ob",
                    },
                },
                {
                    "status": "resolved",
                    "fingerprint": "fp999",
                    "labels": {"alertname": "Recovered", "service": "cart", "namespace": "ob"},
                },
            ],
        }
    )
    incs = parse_alertmanager_incidents(payload)
    assert len(incs) == 1
    assert incs[0]["incident_id"] == "alertmanager:fp123"

    monkeypatch.setenv("OPSWEAVE_ENV", "production")
    monkeypatch.setenv("OPSWEAVE_API_KEY_VIEWER", "v-am")
    monkeypatch.setenv("OPSWEAVE_API_KEY_ANALYST", "a-am")
    app = create_app(
        database_url=f"sqlite:///{(tmp_path / 'am.db').as_posix()}",
        repo_root=tmp_path,
        seed_on_startup=False,
    )
    client = TestClient(app)
    assert (
        client.post(
            "/api/v1/webhooks/alertmanager",
            headers={"X-API-Key": "v-am"},
            json=payload.model_dump(),
        ).status_code
        == 403
    )
    resp = client.post(
        "/api/v1/webhooks/alertmanager?auto_investigate=true",
        headers={"X-API-Key": "a-am"},
        json=payload.model_dump(),
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["accepted"] == 1
    assert len(body["investigation_ids"]) == 1
    assert body["read_only"] is True


def test_cli_demo_and_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as e1:
        cli_main(["status"])
    assert e1.value.code == 0
    st = json.loads(capsys.readouterr().out)
    assert st["read_only_mode"] is True

    out_json = tmp_path / "demo_out.json"
    with pytest.raises(SystemExit) as e2:
        cli_main(["demo", "--format", "json", "--out", str(out_json)])
    assert e2.value.code == 0
    rep = json.loads(out_json.read_text(encoding="utf-8"))
    assert rep["status"] == "SUPPORTED_HYPOTHESIS"
    assert rep["ranked_candidates"][0]["service_id"] == "shop:payment"


def test_gat_adjacency_and_sbom_valid() -> None:
    inc_df = pd.DataFrame([{"candidate_service_id": "a"}, {"candidate_service_id": "b"}])
    adj_empty = _build_incident_adjacency(inc_df, pd.DataFrame())
    assert adj_empty.shape == (2, 2)
    assert float(adj_empty[0, 0]) == 1.0 and float(adj_empty[0, 1]) == 0.0

    edges = pd.DataFrame(
        [{"caller_service_id": "a", "callee_service_id": "b", "faulty_call_count": 10}]
    )
    adj = _build_incident_adjacency(inc_df, edges)
    assert float(adj[0, 1]) > float(adj[1, 0]) > 0.0

    sbom = json.loads(Path("docs/security/sbom.cdx.json").read_text(encoding="utf-8"))
    assert sbom["bomFormat"] == "CycloneDX"
    assert sbom["specVersion"] == "1.5"
    assert len(sbom["components"]) >= 50
