"""Integration test for RE3-OB live API investigation and SQLite backup integrity."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from opsweave.api.app import create_app


@pytest.mark.integration
def test_re3ob_investigation_and_sqlite_backup_roundtrip(tmp_path: Path) -> None:
    if not Path("experiments/fusion/re3ob_v1/multimodal_features.parquet").exists():
        pytest.skip("RE3-OB multimodal features not present locally")

    db_path = tmp_path / "opsweave.db"
    backup_path = tmp_path / "opsweave_backup.db"
    app = create_app(
        database_url=f"sqlite:///{db_path.as_posix()}",
        repo_root=Path("."),
        seed_on_startup=True,
    )
    client = TestClient(app)

    r_re3 = client.get("/api/v1/incidents?source_dataset=RE3-OB&limit=5")
    assert r_re3.status_code == 200
    assert r_re3.json()["total"] == 30
    re3_id = r_re3.json()["items"][0]["incident_id"]

    inv = client.post(
        f"/api/v1/incidents/{re3_id}/investigations",
        json={"idempotency_key": "re3-int-001", "enable_verifier": True},
    )
    assert inv.status_code == 201
    rep = inv.json()
    assert rep["incident_id"] == re3_id
    assert rep["ranked_candidates"]
    assert rep["verified_claims"]

    # Online SQLite backup + integrity verification
    with sqlite3.connect(db_path) as src, sqlite3.connect(backup_path) as dst:
        src.backup(dst)
    with sqlite3.connect(backup_path) as chk:
        ok = chk.execute("PRAGMA integrity_check").fetchone()[0]
        cnt = chk.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
    assert ok == "ok"
    assert cnt >= 495
