"""Unit tests for M9 OTLP/Prometheus adapter, Slack/Discord/PagerDuty digests, and Helm chart."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from opsweave.api.app import create_app
from opsweave.api.formatters import (
    render_discord_embed,
    render_pagerduty_v2,
    render_slack_blocks,
)
from opsweave.cli import main as cli_main
from opsweave.ingestion.generic.otel_adapter import build_signal_input_from_otlp


def test_otlp_and_prometheus_adapter_ranks_orders_top() -> None:
    base = Path("examples/quickstart_otlp")
    sig = build_signal_input_from_otlp(
        incident_id="OTLP:1",
        prom_path=base / "prometheus_range.json",
        spans_path=base / "otlp_spans.json",
        logs_path=base / "otlp_logs.json",
        alert_time=1730000120.0,
        system_id="otel",
    )
    assert set(sig["available_modalities"]) == {"metrics", "logs", "traces"}
    assert sig["ranked_candidates"][0]["service_id"] == "otel:orders"
    assert sig["dependency_edges"][0]["caller_service_id"] == "otel:frontend"
    assert sig["dependency_edges"][0]["callee_service_id"] == "otel:orders"


def test_cli_investigate_otlp(tmp_path: Path) -> None:
    base = Path("examples/quickstart_otlp")
    out = tmp_path / "otlp.json"
    with pytest.raises(SystemExit) as exc:
        cli_main(
            [
                "investigate-otlp",
                "--prom",
                str(base / "prometheus_range.json"),
                "--spans",
                str(base / "otlp_spans.json"),
                "--logs",
                str(base / "otlp_logs.json"),
                "--alert-time",
                "1730000120",
                "--format",
                "json",
                "--out",
                str(out),
            ]
        )
    assert exc.value.code == 0
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["ranked_candidates"][0]["service_id"] == "otel:orders"


def test_digest_formatters_and_export_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rep = {
        "investigation_id": "inv-m9",
        "incident_id": "INC-M9",
        "status": "SUPPORTED_HYPOTHESIS",
        "data_availability": ["metrics", "traces"],
        "summary": "orders elevated latency",
        "ranked_candidates": [
            {"rank": 1, "service_id": "otel:orders", "score": 0.94, "score_is_probability": True}
        ],
        "read_only_next_checks": ["Check orders DB pool"],
    }
    attr = {
        "conformal": {"calibrated": True, "target_90_set": ["otel:orders"], "target_90_size": 1}
    }
    assert render_slack_blocks(rep, attr)["blocks"][0]["type"] == "header"
    assert "embeds" in render_discord_embed(rep, attr)
    pd_p = render_pagerduty_v2(rep, attr)
    assert pd_p["payload"]["custom_details"]["is_causal"] is False
    assert "<SET_PAGERDUTY_ROUTING_KEY>" in pd_p["routing_key"]

    monkeypatch.setenv("OPSWEAVE_ENV", "production")
    monkeypatch.setenv("OPSWEAVE_API_KEY_VIEWER", "vk-m9")
    monkeypatch.setenv("OPSWEAVE_API_KEY_ANALYST", "ak-m9")
    app = create_app(
        database_url=f"sqlite:///{(tmp_path / 'm9.db').as_posix()}",
        repo_root=tmp_path,
        seed_on_startup=False,
    )
    client = TestClient(app)
    inc = client.post(
        "/api/v1/incidents",
        headers={"X-API-Key": "ak-m9"},
        json={"source_case_id": "m9case", "system_id": "otel"},
    ).json()
    inv_id = client.post(
        f"/api/v1/incidents/{inc['incident_id']}/investigations",
        headers={"X-API-Key": "ak-m9"},
        json={},
    ).json()["investigation_id"]
    for fmt, key in (("slack", "blocks"), ("discord", "embeds"), ("pagerduty", "event_action")):
        r = client.get(
            f"/api/v1/investigations/{inv_id}/export?format={fmt}", headers={"X-API-Key": "vk-m9"}
        )
        assert r.status_code == 200
        assert key in r.json()


def test_helm_chart_metadata_and_hardening() -> None:
    chart = yaml.safe_load(Path("deploy/helm/opsweave/Chart.yaml").read_text(encoding="utf-8"))
    values = yaml.safe_load(Path("deploy/helm/opsweave/values.yaml").read_text(encoding="utf-8"))
    assert chart["apiVersion"] == "v2"
    assert values["securityContext"]["runAsNonRoot"] is True
    assert values["securityContext"]["readOnlyRootFilesystem"] is True
    assert values["config"]["allowRemoteLlm"] == "false"
    assert values["networkPolicy"]["enabled"] is True
    assert (Path("deploy/helm/opsweave/templates/deployment.yaml")).exists()
    assert (Path("deploy/helm/opsweave/templates/networkpolicy.yaml")).exists()
    assert (Path(".github/workflows/release.yml")).exists()


def test_public_demo_readonly_mode_allows_get_blocks_post(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPSWEAVE_ENV", "production")
    monkeypatch.setenv("OPSWEAVE_PUBLIC_DEMO_READONLY", "true")
    monkeypatch.setenv("OPSWEAVE_SEED_DEMO_SAMPLES", "true")
    monkeypatch.setenv("OPSWEAVE_API_KEY_ANALYST", "secret-analyst")
    monkeypatch.delenv("OPSWEAVE_API_KEY_VIEWER", raising=False)
    monkeypatch.delenv("OPSWEAVE_API_KEY_ADMIN", raising=False)

    app = create_app(
        database_url=f"sqlite:///{(tmp_path / 'demo.db').as_posix()}",
        repo_root=Path("."),
        seed_on_startup=True,
    )
    client = TestClient(app)
    # Public unauthenticated GET succeeds with viewer-only role
    st = client.get("/api/v1/system/status")
    assert st.status_code == 200
    assert st.json()["auth_mode"] == "public_demo_readonly"
    assert st.json()["role"] == "viewer"
    invs = client.get("/api/v1/investigations").json()["items"]
    assert any(i["investigation_id"] == "demo-quickstart_csv" for i in invs)
    # Public unauthenticated POST strictly blocked (403)
    bad = client.post("/api/v1/incidents", json={"source_case_id": "hack", "system_id": "x"})
    assert bad.status_code == 403
    # Valid analyst key still works
    ok = client.post(
        "/api/v1/incidents",
        headers={"X-API-Key": "secret-analyst"},
        json={"source_case_id": "ok1", "system_id": "x"},
    )
    assert ok.status_code == 201
