"""Unit, security, and contract tests for Phase 7 RAG benchmark, Phase 8 LangGraph, Phase 9 API."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from opsweave.agents.workflow import build_investigation_graph
from opsweave.api.app import create_app
from opsweave.llm.provider import (
    DeterministicGroundedSynthesizer,
    DraftClaim,
    HypothesisDraft,
    OllamaLocalProvider,
)
from opsweave.retrieval.benchmark import evaluate_retrieval_benchmark
from opsweave.retrieval.hybrid import build_runbook_index
from opsweave.schemas.multimodal import EvidenceItem


def test_retrieval_benchmark_runs_and_filters() -> None:
    idx = build_runbook_index(Path("docs/runbooks"))
    res = evaluate_retrieval_benchmark(idx, Path("tests/evaluation/retrieval_benchmark.json"))
    rrf = res["methods"]["rrf_hybrid"]  # type: ignore[index]
    assert rrf["recall_at_3"] >= 0.8
    assert 0.0 <= rrf["ndcg_at_5"] <= 1.0
    assert rrf["filter_accuracy"] == 1.0
    assert rrf["unanswerable_empty_rate"] >= 0.5


def test_ollama_provider_blocks_remote_egress_by_default() -> None:
    with pytest.raises(ValueError, match="Refusing non-loopback"):
        OllamaLocalProvider(base_url="https://api.example.com", allow_remote_llm=False)
    # Loopback allowed; unavailable port falls back cleanly without crashing
    prov = OllamaLocalProvider(base_url="http://127.0.0.1:19999", timeout_seconds=0.5)
    draft = prov.synthesize(
        incident_id="INC:1",
        top_candidates=[("ob:checkoutservice", 0.9)],
        evidence_items=[],
        modalities_present=["metrics"],
    )
    assert draft.used_fallback is True
    assert draft.provider_name == "deterministic"


class _FakeHallucinator(DeterministicGroundedSynthesizer):
    def synthesize(
        self,
        *,
        incident_id: str,
        top_candidates: list[tuple[str, float]],
        evidence_items: list[EvidenceItem],
        modalities_present: list[str],
    ) -> HypothesisDraft:
        d = super().synthesize(
            incident_id=incident_id,
            top_candidates=top_candidates,
            evidence_items=evidence_items,
            modalities_present=modalities_present,
        )
        return d.model_copy(
            update={
                "claims": [
                    *d.claims,
                    DraftClaim(
                        claim_id="fake:1",
                        claim_text="invented span",
                        claim_kind="observation",
                        cited_evidence_ids=["ev:does_not_exist"],
                    ),
                ]
            }
        )


def test_langgraph_verifier_catches_fake_claim_and_abstains() -> None:
    idx = build_runbook_index(Path("docs/runbooks"))
    wf = build_investigation_graph(runbook_index=idx, synthesizer=_FakeHallucinator())
    out = wf.invoke(
        {
            "investigation_id": "inv:test1",
            "incident_id": "RE2-OB:synth",
            "system_id": "ob",
            "enable_verifier": True,
            "signal_summary_input": {
                "available_modalities": ["metrics", "traces"],
                "ranked_candidates": [
                    {"service_id": "ob:checkoutservice", "score": 0.92},
                    {"service_id": "ob:frontend", "score": 0.40},
                ],
                "metrics": {
                    "top_services": [
                        {"service_id": "ob:checkoutservice", "score": 14.0, "summary": "CUSUM high"}
                    ]
                },
                "traces": {
                    "top_services": [
                        {
                            "service_id": "ob:checkoutservice",
                            "score": 2.1,
                            "summary": "self p95 high",
                        }
                    ]
                },
            },
        },
        config={"configurable": {"thread_id": "t-1"}},
    )
    rep = out["report"]
    assert rep["status"] == "SUPPORTED_HYPOTHESIS"
    fake = next(c for c in rep["verified_claims"] if c["claim_id"] == "fake:1")
    assert fake["supported"] is False
    assert fake["unresolved_evidence_ids"] == ["ev:does_not_exist"]


def test_fastapi_rbac_idempotency_sse_and_security_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPSWEAVE_ENV", "production")
    monkeypatch.setenv("OPSWEAVE_API_KEY_VIEWER", "viewer-secret-key")
    monkeypatch.setenv("OPSWEAVE_API_KEY_ANALYST", "analyst-secret-key")
    monkeypatch.setenv("OPSWEAVE_API_KEY_ADMIN", "admin-secret-key")

    app = create_app(
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        repo_root=Path("."),
        seed_on_startup=False,
    )
    client = TestClient(app)

    # Unauthenticated health OK, protected routes fail closed (401)
    h = client.get("/api/v1/health")
    assert h.status_code == 200
    assert h.headers["X-Content-Type-Options"] == "nosniff"
    assert h.headers["X-Frame-Options"] == "DENY"
    assert client.get("/api/v1/incidents").status_code == 401

    vh = {"X-API-Key": "viewer-secret-key"}
    ah = {"X-API-Key": "analyst-secret-key"}

    # Viewer cannot create incidents (403)
    assert (
        client.post(
            "/api/v1/incidents",
            headers=vh,
            json={"source_case_id": "case_a", "system_id": "ob"},
        ).status_code
        == 403
    )

    # Analyst creates incident & triggers idempotent investigation
    r_inc = client.post(
        "/api/v1/incidents",
        headers=ah,
        json={"source_case_id": "case_a", "system_id": "ob"},
    )
    assert r_inc.status_code == 201
    inc_id = r_inc.json()["incident_id"]

    r1 = client.post(
        f"/api/v1/incidents/{inc_id}/investigations",
        headers=ah,
        json={"idempotency_key": "idem-001"},
    )
    r2 = client.post(
        f"/api/v1/incidents/{inc_id}/investigations",
        headers=ah,
        json={"idempotency_key": "idem-001"},
    )
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["investigation_id"] == r2.json()["investigation_id"]
    # Manual incident with no telemetry must honestly abstain
    assert r1.json()["status"] == "DATA_QUALITY_FAILURE"

    inv_id = r1.json()["investigation_id"]
    assert client.get(f"/api/v1/investigations/{inv_id}/evidence", headers=vh).status_code == 200
    assert client.get(f"/api/v1/investigations/{inv_id}/timeline", headers=vh).status_code == 200
    assert client.get(f"/api/v1/investigations/{inv_id}/topology", headers=vh).status_code == 200
    sse = client.get(f"/api/v1/investigations/{inv_id}/events", headers=vh)
    assert sse.status_code == 200 and "event: complete" in sse.text

    fb = client.post(
        "/api/v1/feedback",
        headers=ah,
        json={"investigation_id": inv_id, "verdict": "inconclusive", "notes": "no telemetry"},
    )
    assert fb.status_code == 201
    assert client.get("/api/v1/knowledge/search?q=packet+loss", headers=vh).status_code == 200
    assert client.get("/api/v1/models", headers=vh).status_code == 200
