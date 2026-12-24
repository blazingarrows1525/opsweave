"""Analyst review across restarts, Prometheus metrics, request limits and error envelopes."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from opsweave.api.app import create_app
from opsweave.observability.metrics import AppMetrics

VIEWER, ANALYST = {"X-API-Key": "test-viewer"}, {"X-API-Key": "test-analyst"}


@pytest.fixture(autouse=True)
def _keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPSWEAVE_ENV", "production")
    monkeypatch.setenv("OPSWEAVE_API_KEY_VIEWER", "test-viewer")
    monkeypatch.setenv("OPSWEAVE_API_KEY_ANALYST", "test-analyst")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A checkout without benchmark data, holding one submitted incident with no telemetry."""
    (tmp_path / "docs").mkdir()
    return tmp_path


def _app(repo: Path) -> FastAPI:
    return create_app(
        database_url=f"sqlite:///{(repo / 'app.db').as_posix()}",
        repo_root=repo,
        seed_on_startup=False,
    )


@pytest.fixture
def client(repo: Path) -> Iterator[TestClient]:
    with TestClient(_app(repo), raise_server_exceptions=False) as c:
        yield c


def _pause(client: TestClient) -> str:
    client.post("/api/v1/incidents", json={"source_case_id": "case-1"}, headers=ANALYST)
    res = client.post(
        "/api/v1/incidents/manual:case-1/investigations",
        json={"require_human_review": True},
        headers=ANALYST,
    )
    assert res.status_code == 201
    assert res.json()["status"] == "REQUIRES_HUMAN_REVIEW"
    assert res.json()["human_review_status"] == "pending"
    return str(res.json()["investigation_id"])


def _review(client: TestClient, inv: str, decision: str, headers: dict[str, str]) -> object:
    return client.post(
        f"/api/v1/investigations/{inv}/review",
        json={"decision": decision, "notes": "checked by hand"},
        headers=headers,
    )


@pytest.mark.parametrize(
    ("decision", "review_status"), [("approve", "approved"), ("reject", "rejected")]
)
def test_review_survives_restart_and_runs_once(
    repo: Path, client: TestClient, decision: str, review_status: str
) -> None:
    inv = _pause(client)
    with TestClient(_app(repo)) as restarted:
        assert _review(restarted, inv, decision, VIEWER).status_code == 403  # type: ignore[attr-defined]
        done = _review(restarted, inv, decision, ANALYST)
        assert done.status_code == 200, done.text  # type: ignore[attr-defined]
        body = done.json()  # type: ignore[attr-defined]
        assert body["human_review_status"] == review_status
        assert body["human_review_notes"] == "checked by hand"
        # No telemetry: an approval must not turn an abstention into a supported answer.
        expected = "DATA_QUALITY_FAILURE" if decision == "approve" else "INSUFFICIENT_EVIDENCE"
        assert body["status"] == expected
        stored = restarted.get(f"/api/v1/investigations/{inv}", headers=VIEWER).json()
        assert stored["status"] == expected
        assert _review(restarted, inv, decision, ANALYST).status_code == 409  # type: ignore[attr-defined]


def test_review_unknown_and_lost_checkpoint(repo: Path, client: TestClient) -> None:
    assert _review(client, "missing", "approve", ANALYST).status_code == 404  # type: ignore[attr-defined]
    inv = _pause(client)
    client.app.state.service.checkpointer.delete_thread(inv)  # type: ignore[attr-defined]
    lost = _review(client, inv, "approve", ANALYST)
    assert lost.status_code == 409  # type: ignore[attr-defined]
    assert "no longer available" in lost.json()["error"]["message"]  # type: ignore[attr-defined]


def test_metrics_need_a_key_and_never_leak_ids(client: TestClient) -> None:
    inv = _pause(client)
    client.get(f"/api/v1/investigations/{inv}", headers=VIEWER)
    client.get("/no/such/page", headers=VIEWER)
    assert client.get("/metrics").status_code == 401
    # Prometheus authenticates with a bearer token.
    text = client.get("/metrics", headers={"Authorization": "Bearer test-viewer"}).text
    assert 'route="/api/v1/investigations/{investigation_id}"' in text
    assert 'route="unmatched"' in text
    assert "opsweave_pending_reviews 1.0" in text
    assert 'opsweave_investigations_total{status="REQUIRES_HUMAN_REVIEW"} 1.0' in text
    assert inv not in text and "case-1" not in text


def test_oversized_bodies_are_rejected(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPSWEAVE_MAX_BODY_BYTES", "1000")
    with TestClient(_app(repo)) as c:
        declared = c.post("/api/v1/incidents", content=b"x" * 1001, headers=ANALYST)
        chunked = c.post(
            "/api/v1/incidents", content=(b"x" * 400 for _ in range(4)), headers=ANALYST
        )
        for res in (declared, chunked):
            assert res.status_code == 413
            assert res.json()["error"]["code"] == "payload_too_large"
            assert res.json()["error"]["request_id"] == res.headers["X-Request-ID"]
        ok = c.post("/api/v1/incidents", json={"source_case_id": "small"}, headers=ANALYST)
        assert ok.status_code == 201


def test_only_the_liveness_probe_escapes_the_rate_limit(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPSWEAVE_RATE_LIMIT_RPM", "1")
    with TestClient(_app(repo)) as c:
        codes = [c.get("/api/v1/incidents", headers=VIEWER).status_code for _ in range(2)]
        assert codes == [200, 429]
        assert c.get("/api/v1/health").status_code == 200
        assert c.get("/metrics", headers={"X-API-Key": "guess"}).status_code == 429


def test_a_web_page_can_read_why_it_was_refused(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Browsers hide an answer without CORS headers: the page only learns that something failed."""
    monkeypatch.setenv("OPSWEAVE_CORS_ORIGINS", "http://ui.test")
    monkeypatch.setenv("OPSWEAVE_RATE_LIMIT_RPM", "1")
    monkeypatch.setenv("OPSWEAVE_MAX_BODY_BYTES", "1000")
    page = {"Origin": "http://ui.test"}
    with TestClient(_app(repo)) as c:
        preflight = {**page, "Access-Control-Request-Method": "POST"}
        asked = [c.options("/api/v1/incidents", headers=preflight).status_code for _ in range(3)]
        assert asked == [200, 200, 200]  # they do not count towards the limit
        too_large = c.post("/api/v1/incidents", content=b"x" * 2000, headers=page | ANALYST)
        too_many = c.get("/api/v1/incidents", headers=page | VIEWER)
    assert [too_large.status_code, too_many.status_code] == [413, 429]
    for refusal in (too_large, too_many):
        assert refusal.headers["access-control-allow-origin"] == "http://ui.test"


def test_error_envelopes_hide_input_and_internals(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = client.post("/api/v1/incidents", json={"password": "hunter2"}, headers=ANALYST)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"
    assert "hunter2" not in bad.text

    def boom() -> None:
        raise RuntimeError("secret internal path")

    monkeypatch.setattr(client.app.state.service, "system_status", boom)  # type: ignore[attr-defined]
    crash = client.get("/api/v1/system/status", headers=VIEWER)
    assert crash.status_code == 500
    assert crash.json()["error"]["code"] == "internal_error"
    assert "secret" not in crash.text


def test_alerts_and_dashboard_use_metrics_that_exist() -> None:
    exported = {
        name
        for metric in AppMetrics().registry.collect()
        for name in (
            metric.name,
            f"{metric.name}_total",
            f"{metric.name}_bucket",
            f"{metric.name}_count",
        )
    }
    rules = yaml.safe_load(Path("docker/prometheus/alerts.yml").read_text(encoding="utf-8"))
    assert all(r["annotations"]["runbook"] for g in rules["groups"] for r in g["rules"])
    for path in ("docker/prometheus/alerts.yml", "docker/grafana/dashboards/opsweave.json"):
        used = set(re.findall(r"opsweave_[a-z_]+", Path(path).read_text(encoding="utf-8")))
        assert used and used <= exported, used - exported
