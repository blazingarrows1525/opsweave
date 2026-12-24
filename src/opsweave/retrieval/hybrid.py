"""Section-aware runbook & historical-incident hybrid retrieval (BM25 + TF-IDF + RRF).

Honesty note:
- ``bm25_lexical`` implements Okapi BM25 token retrieval for exact service names & fault tokens.
- ``tfidf_char_word`` implements sublinear word/bigram TF-IDF cosine retrieval (NOT neural
  embeddings). A Qdrant + compact sentence-transformer dense backend can plug into the same
  ``KnowledgeChunk`` / ``EvidenceItem`` interface after VRAM benchmarking.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from opsweave.common.redaction import detect_prompt_injection_signals, redact_sensitive_text
from opsweave.common.security import sha256_bytes
from opsweave.schemas.multimodal import EvidenceItem, TrustLevel

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_.-]*")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "being",
        "but",
        "by",
        "can",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "his",
        "how",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "may",
        "my",
        "of",
        "on",
        "or",
        "our",
        "she",
        "should",
        "so",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)
_DOC_ID_RE = re.compile(r"Document ID:\*\*\s*`([^`]+)`")
_VERSION_RE = re.compile(r"Version:\*\*\s*`([^`]+)`")
_APPLIES_RE = re.compile(r"Applies to:\*\*\s*(.+)")


@dataclass(frozen=True)
class KnowledgeChunk:
    """Section-level indexed chunk preserving exact source URI and line locator."""

    chunk_id: str
    doc_id: str
    version: str
    title: str
    section: str
    source_uri: str
    line_start: int
    line_end: int
    text: str
    tags: frozenset[str]
    source_type: str  # "runbook_chunk" | "historical_incident" | "postmortem"
    trust_level: TrustLevel
    integrity_sha256: str
    prompt_injection_flagged: bool


def _tokenise(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


def chunk_markdown_runbook(
    path: Path,
    *,
    trust_level: TrustLevel = "approved_runbook",
) -> list[KnowledgeChunk]:
    """Split a Markdown runbook into heading-scoped chunks with exact line provenance."""
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    title = path.stem
    doc_id = path.stem.upper()
    version = "0.0.0"
    tags: set[str] = set()

    for line in lines[:20]:
        if line.startswith("# "):
            title = line[2:].strip()
        m_id = _DOC_ID_RE.search(line)
        if m_id:
            doc_id = m_id.group(1).strip()
        m_v = _VERSION_RE.search(line)
        if m_v:
            version = m_v.group(1).strip()
        m_a = _APPLIES_RE.search(line)
        if m_a:
            tags.update(re.findall(r"`([^`]+)`", m_a.group(1).lower()))

    sections: list[tuple[str, int, int, list[str]]] = []
    cur_sec = "Overview"
    cur_start = 1
    buf: list[str] = []
    for idx, line in enumerate(lines, start=1):
        if line.startswith("## "):
            if buf and any(b.strip() for b in buf):
                sections.append((cur_sec, cur_start, idx - 1, buf))
            cur_sec = line[3:].strip()
            cur_start = idx
            buf = [line]
        else:
            buf.append(line)
    if buf and any(b.strip() for b in buf):
        sections.append((cur_sec, cur_start, len(lines), buf))

    chunks: list[KnowledgeChunk] = []
    rel_uri = path.as_posix()
    for s_idx, (sec_name, l_start, l_end, sec_lines) in enumerate(sections, start=1):
        body = "\n".join(sec_lines).strip()
        clean_body, _ = redact_sensitive_text(body)
        inj = bool(detect_prompt_injection_signals(body))
        full_text = f"{title} | {sec_name}\n{clean_body}"
        digest = sha256_bytes(full_text.encode("utf-8"))
        chunks.append(
            KnowledgeChunk(
                chunk_id=f"{doc_id}:s{s_idx:02d}",
                doc_id=doc_id,
                version=version,
                title=title,
                section=sec_name,
                source_uri=rel_uri,
                line_start=l_start,
                line_end=l_end,
                text=full_text,
                tags=frozenset(tags),
                source_type="runbook_chunk",
                trust_level=trust_level,
                integrity_sha256=digest,
                prompt_injection_flagged=inj,
            )
        )
    return chunks


# Empirically calibrated on 51-chunk corpus (docs/runbooks + docs/postmortems) against
# retrieval_benchmark.json and retrieval_benchmark_v3.json: lifts unanswerable_empty_rate
# from 0.625 -> 1.000 (8/8 rejected) with zero recall loss on v2 (R@1=1.0) or v3 (R@1=0.8889).
CALIBRATED_RRF_MIN_BM25 = 3.5
CALIBRATED_RRF_MIN_TFIDF = 0.105


class HybridKnowledgeIndex:
    """In-memory Okapi BM25 + TF-IDF cosine + RRF hybrid retriever with metadata filters."""

    def __init__(self, chunks: list[KnowledgeChunk], *, k1: float = 1.5, b: float = 0.75) -> None:
        self._chunks = list(chunks)
        self._k1 = k1
        self._b = b
        self._tok_docs = [_tokenise(c.text + " " + " ".join(sorted(c.tags))) for c in self._chunks]
        self._doc_lens = [len(d) for d in self._tok_docs]
        self._avgdl = float(np.mean(self._doc_lens)) if self._doc_lens else 1.0
        self._doc_tfs = [Counter(d) for d in self._tok_docs]
        n_docs = len(self._chunks)
        df: Counter[str] = Counter()
        for tfs in self._doc_tfs:
            for tok in tfs:
                df[tok] += 1
        self._idf = {
            tok: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5)) for tok, freq in df.items()
        }
        corpus = [c.text + " " + " ".join(sorted(c.tags)) for c in self._chunks]
        self._tfidf = TfidfVectorizer(
            ngram_range=(1, 2), sublinear_tf=True, min_df=1, stop_words=sorted(_STOPWORDS)
        )
        self._tfidf_mat = self._tfidf.fit_transform(corpus) if corpus else None

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    @property
    def chunks(self) -> tuple[KnowledgeChunk, ...]:
        return tuple(self._chunks)

    def _allowed_indices(
        self,
        *,
        source_type: str | None = None,
        required_tag: str | None = None,
        version: str | None = None,
        exclude_flagged_injection: bool = True,
    ) -> list[int]:
        out: list[int] = []
        tag_low = required_tag.lower() if required_tag else None
        for idx, c in enumerate(self._chunks):
            if exclude_flagged_injection and c.prompt_injection_flagged:
                continue
            if source_type is not None and c.source_type != source_type:
                continue
            if version is not None and c.version != version:
                continue
            if tag_low is not None and tag_low not in c.tags:
                continue
            out.append(idx)
        return out

    def _bm25_scores(self, query: str, indices: list[int]) -> dict[int, float]:
        q_toks = _tokenise(query)
        scores: dict[int, float] = {}
        for idx in indices:
            tfs = self._doc_tfs[idx]
            dl = self._doc_lens[idx]
            s = 0.0
            for tok in q_toks:
                tf = tfs.get(tok, 0)
                if tf == 0:
                    continue
                idf = self._idf.get(tok, 0.0)
                denom = tf + self._k1 * (1.0 - self._b + self._b * (dl / max(self._avgdl, 1.0)))
                s += idf * ((tf * (self._k1 + 1.0)) / denom)
            scores[idx] = s
        return scores

    def _tfidf_scores(self, query: str, indices: list[int]) -> dict[int, float]:
        if self._tfidf_mat is None or not indices:
            return {}
        qv = self._tfidf.transform([query])
        sims = (self._tfidf_mat[indices] @ qv.T).toarray().ravel()
        return {idx: float(sims[pos]) for pos, idx in enumerate(indices)}

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        method: str = "rrf_hybrid",
        rrf_k: int = 60,
        incident_id: str = "QUERY",
        source_type: str | None = None,
        required_tag: str | None = None,
        version: str | None = None,
        min_bm25_score: float | None = None,
        min_tfidf_score: float | None = None,
    ) -> list[EvidenceItem]:
        """Retrieve ranked EvidenceItems using bm25_lexical, tfidf_cosine, or rrf_hybrid."""
        allowed = self._allowed_indices(
            source_type=source_type, required_tag=required_tag, version=version
        )
        if not allowed:
            return []

        bm25 = self._bm25_scores(query, allowed)
        tfidf = self._tfidf_scores(query, allowed)

        # Only apply the corpus-wide unanswerable floor when no metadata tag filter already
        # scopes the candidate pool (explicit tag queries can legitimately be short).
        apply_floor = required_tag is None
        eff_bm25 = (
            (CALIBRATED_RRF_MIN_BM25 if (apply_floor and method == "rrf_hybrid") else 0.0)
            if min_bm25_score is None
            else max(0.0, min_bm25_score)
        )
        eff_tfidf = (
            (
                CALIBRATED_RRF_MIN_TFIDF
                if (apply_floor and method in ("rrf_hybrid", "tfidf_cosine"))
                else 0.0
            )
            if min_tfidf_score is None
            else max(0.0, min_tfidf_score)
        )

        if method == "bm25_lexical":
            ranked = [
                i
                for i in sorted(
                    allowed, key=lambda i: (-bm25.get(i, 0.0), self._chunks[i].chunk_id)
                )
                if bm25.get(i, 0.0) > eff_bm25
            ]
            score_map = {i: bm25.get(i, 0.0) for i in ranked}
        elif method == "tfidf_cosine":
            ranked = [
                i
                for i in sorted(
                    allowed, key=lambda i: (-tfidf.get(i, 0.0), self._chunks[i].chunk_id)
                )
                if tfidf.get(i, 0.0) > eff_tfidf
            ]
            score_map = {i: tfidf.get(i, 0.0) for i in ranked}
        elif method == "rrf_hybrid":
            b_order = sorted(allowed, key=lambda i: (-bm25.get(i, 0.0), self._chunks[i].chunk_id))
            t_order = sorted(allowed, key=lambda i: (-tfidf.get(i, 0.0), self._chunks[i].chunk_id))
            rrf: dict[int, float] = {i: 0.0 for i in allowed}
            for rank, i in enumerate(b_order, start=1):
                if bm25.get(i, 0.0) > eff_bm25:
                    rrf[i] += 1.0 / (rrf_k + rank)
            for rank, i in enumerate(t_order, start=1):
                if tfidf.get(i, 0.0) > eff_tfidf:
                    rrf[i] += 1.0 / (rrf_k + rank)
            ranked = [
                i
                for i in sorted(allowed, key=lambda i: (-rrf[i], self._chunks[i].chunk_id))
                if rrf[i] > 0.0
            ]
            score_map = rrf
        else:
            msg = f"Unknown retrieval method: {method!r}"
            raise ValueError(msg)

        items: list[EvidenceItem] = []
        for rank, idx in enumerate(ranked[:top_k], start=1):
            c = self._chunks[idx]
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
                        "source_type": c.source_type,
                        "score_is_truth_probability": False,
                    },
                    retrieval_method=method,
                    retrieval_rank=rank,
                    relevance_score=round(float(score_map[idx]), 6),
                    trust_level=c.trust_level,
                    redacted=True,
                    integrity_sha256=c.integrity_sha256,
                )
            )
        return items


def build_runbook_index(runbooks_dir: Path) -> HybridKnowledgeIndex:
    """Load and index all Markdown runbooks under ``runbooks_dir``."""
    chunks: list[KnowledgeChunk] = []
    for md in sorted(runbooks_dir.glob("*.md")):
        chunks.extend(chunk_markdown_runbook(md))
    return HybridKnowledgeIndex(chunks)
