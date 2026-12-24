"""Unit tests for M18a dense-gated RRF behavior & postmortem cache invalidation (CI-safe)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from opsweave.api.service import OpsWeaveBackendService
from opsweave.persistence.database import create_db_engine, init_schema, make_session_factory
from opsweave.schemas.multimodal import EvidenceItem


class _FakeDenseIndex:
    def __init__(self, hits: list[EvidenceItem]) -> None:
        self._hits = hits
        self.calls: list[dict[str, Any]] = []
        self.closed = False

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        source_type: str | None = None,
        min_cosine_score: float = 0.0,
    ) -> list[EvidenceItem]:
        self.calls.append(
            {
                "query": query,
                "top_k": top_k,
                "source_type": source_type,
                "min_cosine_score": min_cosine_score,
            }
        )
        return list(self._hits)

    def close(self) -> None:
        self.closed = True


def _ev(eid: str, doc_id: str, score: float = 0.6) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=eid,
        incident_id="QUERY",
        evidence_type="runbook_chunk",
        source_uri="docs/runbooks/x.md",
        exact_locator=f"{doc_id}:Overview:L1-L5",
        service_ids=["loss"],
        summary="packet loss",
        structured_facts={"doc_id": doc_id},
        retrieval_method="qdrant_dense",
        retrieval_rank=1,
        relevance_score=score,
        trust_level="approved_runbook",
        redacted=True,
        integrity_sha256="a" * 64,
    )


def test_dense_rrf_gates_on_cos_035_and_invalidates_on_postmortem_ingest(
    tmp_path: Path, monkeypatch: Any
) -> None:
    rb_dir = tmp_path / "docs" / "runbooks"
    rb_dir.mkdir(parents=True)
    (rb_dir / "rb-loss.md").write_text(
        "# Packet Loss\n- **Document ID:** `RB-NET-LOSS-001`\n"
        "- **Applies to:** `loss`\n\n## Fix\nPacket loss drops traffic.\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("OPSWEAVE_POSTMORTEMS_DIR", str(tmp_path / "pm_up"))
    eng = create_db_engine(f"sqlite:///{(tmp_path / 'd.db').as_posix()}")
    init_schema(eng)
    svc = OpsWeaveBackendService(session_factory=make_session_factory(eng), repo_root=tmp_path)

    # Empty dense hits must suppress lexical overlap (e.g. etcd quorum "loss")
    fake_empty = _FakeDenseIndex([])
    svc._dense_runbook_index = fake_empty
    assert svc.search_knowledge("kubernetes etcd quorum loss", method="rrf_bm25_qdrant_dense") == []
    assert fake_empty.calls[0]["min_cosine_score"] == 0.35
    assert fake_empty.calls[0]["source_type"] is None

    # Non-empty dense hit fuses with lexical and preserves source_type forwarding
    fake_hit = _FakeDenseIndex([_ev("ev:RB-NET-LOSS-001:s01", "RB-NET-LOSS-001")])
    svc._dense_runbook_index = fake_hit
    res = svc.search_knowledge(
        "packet loss", method="rrf_bm25_qdrant_dense", source_type="runbook_chunk"
    )
    assert res and res[0]["retrieval_method"] == "rrf_bm25_qdrant_dense"
    assert fake_hit.calls[0]["source_type"] == "runbook_chunk"

    # Ingesting a new postmortem closes & invalidates cached dense index
    svc.ingest_postmortem(
        doc_id="PM-M18-CACHE-001",
        markdown="# Test\n- **Document ID:** `PM-M18-CACHE-001`\n## Note\nClean.\n",
    )
    assert fake_hit.closed is True
    assert svc._dense_runbook_index is None
    eng.dispose()
