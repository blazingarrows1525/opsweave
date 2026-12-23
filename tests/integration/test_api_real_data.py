"""End-to-end integration test executing FastAPI + LangGraph on real RE1/RE2 benchmark data."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from opsweave.api.app import create_app


@pytest.mark.integration
def test_real_re2ob_investigation_end_to_end_via_api(tmp_path: Path) -> None:
    feat_path = Path("experiments/fusion/re2ob_full_v1/multimodal_features.parquet")
    if not feat_path.exists():
        pytest.skip("RE2-OB multimodal features not present locally")

    app = create_app(
        database_url=f"sqlite:///{(tmp_path / 'api_e2e.db').as_posix()}",
        repo_root=Path("."),
        seed_on_startup=True,
    )
    client = TestClient(app)
    status_res = client.get("/api/v1/system/status")
    assert status_res.status_code == 200
    st = status_res.json()
    assert st["incidents_indexed"] >= 465
    assert st["runbook_chunks"] >= 16
    assert st["historical_chunks"] == 90

    re2_list = client.get("/api/v1/incidents?source_dataset=RE2-OB&limit=5")
    assert re2_list.status_code == 200
    assert re2_list.json()["total"] == 90
    first_inc_id = re2_list.json()["items"][0]["incident_id"]

    inv_res = client.post(
        f"/api/v1/incidents/{first_inc_id}/investigations",
        json={"idempotency_key": "int-test-001", "enable_verifier": True},
    )
    assert inv_res.status_code == 201
    report = inv_res.json()
    assert report["incident_id"] == first_inc_id
    assert len(report["ranked_candidates"]) >= 10
    assert len(report["evidence_items"]) >= 1
    assert len(report["runbook_references"]) >= 1
    assert len(report["dependency_edges"]) >= 1
    assert report["status"] in {
        "SUPPORTED_HYPOTHESIS",
        "LOW_CONFIDENCE",
        "CONFLICTING_EVIDENCE",
        "INSUFFICIENT_EVIDENCE",
    }
    # Every verified factual claim must carry resolved evidence IDs
    ev_ids = {
        e["evidence_id"]
        for e in (
            report["evidence_items"] + report["historical_matches"] + report["runbook_references"]
        )
    }
    for vc in report["verified_claims"]:
        assert all(eid in ev_ids for eid in vc["resolved_evidence_ids"])

    # Verify knowledge search and model metrics endpoints serve real artifacts
    ks = client.get("/api/v1/knowledge/search?q=network+delay+upstream+self-time")
    assert ks.status_code == 200 and len(ks.json()["items"]) >= 1
    models = client.get("/api/v1/models")
    assert models.status_code == 200 and len(models.json()["items"]) >= 4
