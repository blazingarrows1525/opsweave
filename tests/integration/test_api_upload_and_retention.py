"""Integration tests for inline telemetry upload API and admin retention purge."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from opsweave.api.app import create_app
from opsweave.persistence.models import InvestigationRow

VIEWER = {"X-API-Key": "tv"}
ANALYST = {"X-API-Key": "ta"}
ADMIN = {"X-API-Key": "tad"}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPSWEAVE_ENV", "production")
    monkeypatch.setenv("OPSWEAVE_API_KEY_VIEWER", "tv")
    monkeypatch.setenv("OPSWEAVE_API_KEY_ANALYST", "ta")
    monkeypatch.setenv("OPSWEAVE_API_KEY_ADMIN", "tad")


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    (tmp_path / "docs").mkdir()
    app = create_app(
        database_url=f"sqlite:///{(tmp_path / 'api.db').as_posix()}",
        repo_root=tmp_path,
        seed_on_startup=False,
    )
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_upload_tabular_telemetry_rbac_and_idempotency(client: TestClient) -> None:
    qdir = Path("examples/quickstart_incident")
    payload = {
        "source_case_id": "upload-csv-01",
        "system_id": "shop",
        "format": "tabular",
        "alert_time": 1730000240.0,
        "metrics_csv": (qdir / "metrics.csv").read_text(encoding="utf-8"),
        "logs_jsonl": (qdir / "logs.jsonl").read_text(encoding="utf-8"),
        "traces_csv": (qdir / "traces.csv").read_text(encoding="utf-8"),
        "idempotency_key": "idem-upload-1",
    }
    assert (
        client.post(
            "/api/v1/investigations/from-telemetry", json=payload, headers=VIEWER
        ).status_code
        == 403
    )
    r1 = client.post("/api/v1/investigations/from-telemetry", json=payload, headers=ANALYST)
    assert r1.status_code == 201, r1.text
    body = r1.json()
    assert body["incident"]["incident_id"] == "upload:shop:upload-csv-01"
    inv = body["investigation"]
    assert inv["ranked_candidates"][0]["service_id"] == "shop:payment"
    assert inv["verified_claims"]
    assert all(c["supported"] for c in inv["verified_claims"])
    # Raw telemetry strings must not be stored in incident metadata
    assert "metrics_csv" not in body["incident"]["metadata_json"]

    r2 = client.post("/api/v1/investigations/from-telemetry", json=payload, headers=ANALYST)
    assert r2.status_code == 201
    assert r2.json()["investigation"]["investigation_id"] == inv["investigation_id"]


def test_upload_otlp_telemetry_and_validation_errors(client: TestClient) -> None:
    odir = Path("examples/quickstart_otlp")
    payload = {
        "source_case_id": "upload-otlp-01",
        "system_id": "otel",
        "format": "otlp",
        "alert_time": 1730000120.0,
        "prometheus_json": json.loads((odir / "prometheus_range.json").read_text(encoding="utf-8")),
        "otlp_spans_json": json.loads((odir / "otlp_spans.json").read_text(encoding="utf-8")),
        "otlp_logs_json": json.loads((odir / "otlp_logs.json").read_text(encoding="utf-8")),
    }
    res = client.post("/api/v1/investigations/from-telemetry", json=payload, headers=ANALYST)
    assert res.status_code == 201, res.text
    assert res.json()["investigation"]["ranked_candidates"][0]["service_id"] == "otel:orders"

    bad_tab = {"source_case_id": "bad1", "format": "tabular"}
    assert (
        client.post(
            "/api/v1/investigations/from-telemetry", json=bad_tab, headers=ANALYST
        ).status_code
        == 400
    )
    no_table = client.post(
        "/api/v1/investigations/from-telemetry",
        json={**bad_tab, "metrics_csv": "this is not a table"},
        headers=ANALYST,
    )
    assert no_table.status_code == 400
    assert "not a table OpsWeave can read" in no_table.json()["error"]["message"]
    bad_otlp = {"source_case_id": "bad2", "format": "otlp"}
    assert (
        client.post(
            "/api/v1/investigations/from-telemetry", json=bad_otlp, headers=ANALYST
        ).status_code
        == 400
    )
    bad_id = {"source_case_id": "../escape", "format": "otlp"}
    assert (
        client.post(
            "/api/v1/investigations/from-telemetry", json=bad_id, headers=ANALYST
        ).status_code
        == 422
    )


def test_admin_retention_purge_dry_run_execute_and_pending_guard(client: TestClient) -> None:
    qdir = Path("examples/quickstart_incident")
    base = {
        "system_id": "shop",
        "format": "tabular",
        "alert_time": 1730000240.0,
        "metrics_csv": (qdir / "metrics.csv").read_text(encoding="utf-8"),
    }
    done_inv = client.post(
        "/api/v1/investigations/from-telemetry",
        json={**base, "source_case_id": "old-done"},
        headers=ANALYST,
    ).json()["investigation"]["investigation_id"]
    pend_inv = client.post(
        "/api/v1/investigations/from-telemetry",
        json={**base, "source_case_id": "old-pend", "require_human_review": True},
        headers=ANALYST,
    ).json()["investigation"]["investigation_id"]
    client.post(
        "/api/v1/feedback",
        json={"investigation_id": done_inv, "verdict": "confirmed", "notes": "ok"},
        headers=ANALYST,
    )

    # Backdate both rows by 45 days
    svc = client.app.state.service  # type: ignore[attr-defined]
    old_ts = datetime.now(tz=UTC) - timedelta(days=45)
    with svc.session_factory() as db:
        for iid in (done_inv, pend_inv):
            row = db.get(InvestigationRow, iid)
            assert row is not None
            row.created_at_utc = old_ts
        db.commit()

    # Non-admin denied
    assert (
        client.post(
            "/api/v1/admin/retention/purge", json={"older_than_days": 30}, headers=ANALYST
        ).status_code
        == 403
    )

    # Dry-run matches only completed row by default
    dry = client.post(
        "/api/v1/admin/retention/purge",
        json={"older_than_days": 30, "dry_run": True},
        headers=ADMIN,
    )
    assert dry.status_code == 200
    assert dry.json()["matched_count"] == 1
    assert dry.json()["deleted_count"] == 0
    assert client.get(f"/api/v1/investigations/{done_inv}", headers=VIEWER).status_code == 200

    # Execute deletes done_inv + feedback, keeps pend_inv
    exe = client.post(
        "/api/v1/admin/retention/purge",
        json={"older_than_days": 30, "dry_run": False},
        headers=ADMIN,
    )
    assert exe.status_code == 200
    assert exe.json()["deleted_count"] == 1
    assert client.get(f"/api/v1/investigations/{done_inv}", headers=VIEWER).status_code == 404
    assert client.get(f"/api/v1/investigations/{pend_inv}", headers=VIEWER).status_code == 200

    # Explicit include_pending_reviews deletes waiting investigation
    exe2 = client.post(
        "/api/v1/admin/retention/purge",
        json={"older_than_days": 30, "dry_run": False, "include_pending_reviews": True},
        headers=ADMIN,
    )
    assert exe2.json()["deleted_count"] == 1
    assert client.get(f"/api/v1/investigations/{pend_inv}", headers=VIEWER).status_code == 404


def test_concurrent_same_case_upload_never_500s(client: TestClient) -> None:
    from concurrent.futures import ThreadPoolExecutor

    qdir = Path("examples/quickstart_incident")
    payload = {
        "source_case_id": "concurrent-csv-01",
        "system_id": "shop",
        "format": "tabular",
        "alert_time": 1730000240.0,
        "metrics_csv": (qdir / "metrics.csv").read_text(encoding="utf-8"),
    }

    def _hit(_: int) -> int:
        return client.post(
            "/api/v1/investigations/from-telemetry", json=payload, headers=ANALYST
        ).status_code

    with ThreadPoolExecutor(max_workers=4) as ex:
        codes = list(ex.map(_hit, range(8)))
    assert all(c == 201 for c in codes), codes
