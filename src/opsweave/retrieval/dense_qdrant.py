"""Embedded Qdrant + compact sentence-transformers dense retriever (no Docker required).

Uses Qdrant local on-disk/in-memory mode so dense vector search plugs cleanly into the
exact same ``KnowledgeChunk`` / ``EvidenceItem`` interface as ``HybridKnowledgeIndex``.
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

import numpy as np

from opsweave.retrieval.hybrid import HybridKnowledgeIndex, KnowledgeChunk
from opsweave.schemas.multimodal import EvidenceItem


def _stable_point_id(chunk_id: str) -> str:
    digest = hashlib.sha1(chunk_id.encode("utf-8"), usedforsecurity=False).digest()
    return str(uuid.UUID(bytes=digest[:16]))


class DenseQdrantIndex:
    """Dense vector store backed by embedded Qdrant + sentence-transformers."""

    def __init__(
        self,
        chunks: list[KnowledgeChunk],
        *,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        collection_name: str = "opsweave_knowledge",
        storage_path: str = ":memory:",
        device: str | None = None,
    ) -> None:
        import torch
        from qdrant_client import QdrantClient, models
        from sentence_transformers import SentenceTransformer

        self._chunks = list(chunks)
        self._chunk_by_id = {c.chunk_id: c for c in self._chunks}
        self._model_name = model_name
        self._collection = collection_name
        self._device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self._encoder = SentenceTransformer(model_name, device=self._device)
        texts = [c.text + " " + " ".join(sorted(c.tags)) for c in self._chunks]
        vecs = np.asarray(
            self._encoder.encode(
                texts,
                batch_size=32,
                normalize_embeddings=True,
                show_progress_bar=False,
            ),
            dtype="float32",
        )
        self._dim = int(vecs.shape[1]) if vecs.size else 384
        self._client = QdrantClient(path=storage_path)
        if self._client.collection_exists(collection_name):
            self._client.delete_collection(collection_name)
        self._client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(size=self._dim, distance=models.Distance.COSINE),
        )
        points = [
            models.PointStruct(
                id=_stable_point_id(c.chunk_id),
                vector=vecs[i].tolist(),
                payload={
                    "chunk_id": c.chunk_id,
                    "doc_id": c.doc_id,
                    "source_type": c.source_type,
                    "version": c.version,
                    "tags": sorted(c.tags),
                    "prompt_injection_flagged": c.prompt_injection_flagged,
                },
            )
            for i, c in enumerate(self._chunks)
        ]
        if points:
            self._client.upsert(collection_name=collection_name, points=points)
        self._models = models

    @property
    def device(self) -> str:
        return self._device

    @property
    def vector_dim(self) -> int:
        return self._dim

    def close(self) -> None:
        self._client.close()

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        incident_id: str = "QUERY",
        source_type: str | None = None,
        required_tag: str | None = None,
        min_cosine_score: float = 0.0,
    ) -> list[EvidenceItem]:
        """Search embedded Qdrant with cosine similarity and strict metadata/safety filters."""
        q_vec = np.asarray(
            self._encoder.encode([query], normalize_embeddings=True, show_progress_bar=False),
            dtype="float32",
        )[0].tolist()
        must: list[Any] = [
            self._models.FieldCondition(
                key="prompt_injection_flagged",
                match=self._models.MatchValue(value=False),
            )
        ]
        if source_type is not None:
            must.append(
                self._models.FieldCondition(
                    key="source_type", match=self._models.MatchValue(value=source_type)
                )
            )
        if required_tag is not None:
            must.append(
                self._models.FieldCondition(
                    key="tags", match=self._models.MatchValue(value=required_tag.lower())
                )
            )
        resp = self._client.query_points(
            collection_name=self._collection,
            query=q_vec,
            query_filter=self._models.Filter(must=must),
            limit=top_k,
        )
        items: list[EvidenceItem] = []
        rank = 0
        for pt in resp.points:
            score = float(pt.score)
            if score < min_cosine_score:
                continue
            payload = pt.payload or {}
            c = self._chunk_by_id.get(str(payload.get("chunk_id", "")))
            if c is None:
                continue
            rank += 1
            items.append(
                EvidenceItem(
                    evidence_id=f"ev:{c.chunk_id}",
                    incident_id=incident_id,
                    evidence_type=(
                        "runbook_chunk"
                        if c.source_type == "runbook_chunk"
                        else "historical_incident"
                    ),
                    source_uri=c.source_uri,
                    exact_locator=f"{c.doc_id}:{c.section}:L{c.line_start}-L{c.line_end}",
                    service_ids=sorted(c.tags),
                    summary=c.text[:400],
                    structured_facts={
                        "doc_id": c.doc_id,
                        "section": c.section,
                        "version": c.version,
                        "score_is_truth_probability": False,
                        "embedding_model": self._model_name,
                    },
                    retrieval_method="qdrant_dense",
                    retrieval_rank=rank,
                    relevance_score=round(score, 6),
                    trust_level=c.trust_level,
                    redacted=True,
                    integrity_sha256=c.integrity_sha256,
                )
            )
        return items


def fuse_rrf(
    lexical_hits: list[EvidenceItem],
    dense_hits: list[EvidenceItem],
    *,
    top_k: int = 5,
    rrf_k: int = 60,
) -> list[EvidenceItem]:
    """Reciprocal Rank Fusion between BM25/TF-IDF and Qdrant dense hits."""
    scores: dict[str, float] = {}
    by_id: dict[str, EvidenceItem] = {}
    for rank, item in enumerate(lexical_hits, start=1):
        scores[item.evidence_id] = scores.get(item.evidence_id, 0.0) + 1.0 / (rrf_k + rank)
        by_id.setdefault(item.evidence_id, item)
    for rank, item in enumerate(dense_hits, start=1):
        scores[item.evidence_id] = scores.get(item.evidence_id, 0.0) + 1.0 / (rrf_k + rank)
        by_id.setdefault(item.evidence_id, item)
    ordered = sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:top_k]
    return [
        by_id[eid].model_copy(
            update={
                "retrieval_method": "rrf_bm25_qdrant_dense",
                "retrieval_rank": rank,
                "relevance_score": round(float(sc), 6),
            }
        )
        for rank, (eid, sc) in enumerate(ordered, start=1)
    ]


def build_dual_indexes(
    chunks: list[KnowledgeChunk],
    *,
    model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
    storage_path: str = ":memory:",
) -> tuple[HybridKnowledgeIndex, DenseQdrantIndex]:
    return (
        HybridKnowledgeIndex(chunks),
        DenseQdrantIndex(chunks, model_name=model_name, storage_path=storage_path),
    )
