"""Redacted, injection-screened incident postmortem ingestion for Hybrid RAG (Phase 7).

All postmortem chunks preserve exact heading/line provenance, carry ``source_type="postmortem"``
and ``trust_level="untrusted_document"`` by default (never auto-promoted to ``approved_runbook``),
and exclude prompt-injection-flagged sections from default retrieval.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from opsweave.common.redaction import detect_prompt_injection_signals, redact_sensitive_text
from opsweave.common.security import sha256_bytes
from opsweave.retrieval.hybrid import HybridKnowledgeIndex, KnowledgeChunk
from opsweave.schemas.multimodal import TrustLevel

MAX_POSTMORTEM_BYTES = 65_536
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_DOC_ID_RE = re.compile(r"Document ID:\*\*\s*`([^`]+)`")
_VERSION_RE = re.compile(r"Version:\*\*\s*`([^`]+)`")
_INCIDENT_RE = re.compile(r"Incident ID:\*\*\s*`([^`]+)`")
_SYSTEM_RE = re.compile(r"System:\*\*\s*`([^`]+)`")
_ORIGIN_RE = re.compile(r"Origin:\*\*\s*`([^`]+)`")
_APPLIES_RE = re.compile(r"Applies to:\*\*\s*(.+)")


@dataclass(frozen=True)
class PostmortemIngestReceipt:
    """Audit receipt emitted when a postmortem Markdown document is ingested."""

    doc_id: str
    stored_path: str
    integrity_sha256: str
    total_chunks: int
    indexed_chunks: int
    quarantined_chunks: int
    redactions_applied: int
    trust_level: TrustLevel
    origin: str


def _parse_metadata(lines: list[str], fallback_stem: str) -> tuple[str, str, str, str, set[str]]:
    title = fallback_stem
    doc_id = fallback_stem.upper()
    version = "1.0.0"
    origin = "operator_submitted"
    tags: set[str] = set()
    for line in lines[:24]:
        if line.startswith("# "):
            title = line[2:].strip()
        m_id = _DOC_ID_RE.search(line)
        if m_id:
            doc_id = m_id.group(1).strip()
        m_v = _VERSION_RE.search(line)
        if m_v:
            version = m_v.group(1).strip()
        m_inc = _INCIDENT_RE.search(line)
        if m_inc:
            tags.add(m_inc.group(1).strip().lower())
        m_sys = _SYSTEM_RE.search(line)
        if m_sys:
            tags.add(m_sys.group(1).strip().lower())
        m_orig = _ORIGIN_RE.search(line)
        if m_orig:
            origin = m_orig.group(1).strip()
        m_a = _APPLIES_RE.search(line)
        if m_a:
            tags.update(re.findall(r"`([^`]+)`", m_a.group(1).lower()))
    return title, doc_id, version, origin, tags


def chunk_markdown_postmortem(
    path: Path,
    *,
    raw_override: str | None = None,
    trust_level: TrustLevel = "untrusted_document",
) -> tuple[list[KnowledgeChunk], int, str]:
    """Parse a Markdown postmortem into redacted, injection-screened chunks.

    Returns ``(chunks, redactions_applied, origin)``.
    """
    raw = raw_override if raw_override is not None else path.read_text(encoding="utf-8")
    raw_bytes = raw.encode("utf-8")
    if len(raw_bytes) > MAX_POSTMORTEM_BYTES:
        msg = f"Postmortem exceeds {MAX_POSTMORTEM_BYTES} bytes limit ({len(raw_bytes)} bytes)."
        raise ValueError(msg)
    if not raw.strip():
        msg = "Postmortem content must not be empty."
        raise ValueError(msg)

    lines = raw.splitlines()
    title, doc_id, version, origin, tags = _parse_metadata(lines, path.stem)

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
    redactions_total = 0
    rel_uri = path.as_posix()
    for s_idx, (sec_name, l_start, l_end, sec_lines) in enumerate(sections, start=1):
        body = "\n".join(sec_lines).strip()
        clean_body, r_tags = redact_sensitive_text(body)
        redactions_total += len(r_tags)
        inj = bool(detect_prompt_injection_signals(body))
        full_text = f"{title} [postmortem:{origin}] | {sec_name}\n{clean_body}"
        digest = sha256_bytes(full_text.encode("utf-8"))
        chunks.append(
            KnowledgeChunk(
                chunk_id=f"{doc_id}:pm{s_idx:02d}",
                doc_id=doc_id,
                version=version,
                title=title,
                section=sec_name,
                source_uri=rel_uri,
                line_start=l_start,
                line_end=l_end,
                text=full_text,
                tags=frozenset(tags),
                source_type="postmortem",
                trust_level=trust_level,
                integrity_sha256=digest,
                prompt_injection_flagged=inj,
            )
        )
    # Whole-document quarantine: if any section of an untrusted postmortem carries
    # prompt-injection signals, exclude every chunk of that document from default RAG.
    if any(c.prompt_injection_flagged for c in chunks):
        chunks = [
            KnowledgeChunk(
                chunk_id=c.chunk_id,
                doc_id=c.doc_id,
                version=c.version,
                title=c.title,
                section=c.section,
                source_uri=c.source_uri,
                line_start=c.line_start,
                line_end=c.line_end,
                text=c.text,
                tags=c.tags,
                source_type=c.source_type,
                trust_level=c.trust_level,
                integrity_sha256=c.integrity_sha256,
                prompt_injection_flagged=True,
            )
            for c in chunks
        ]
    return chunks, redactions_total, origin


def ingest_postmortem_markdown(
    *,
    doc_id: str,
    markdown: str,
    target_dir: Path,
    trust_level: TrustLevel = "untrusted_document",
) -> tuple[list[KnowledgeChunk], PostmortemIngestReceipt]:
    """Validate, redact, persist atomically, and chunk an operator-submitted postmortem."""
    safe_id = doc_id.strip()
    if not _SAFE_ID_RE.match(safe_id):
        msg = f"Invalid postmortem doc_id {doc_id!r}; use [A-Za-z0-9._-] (1-64 chars)."
        raise ValueError(msg)
    if len(markdown.encode("utf-8")) > MAX_POSTMORTEM_BYTES:
        msg = f"Postmortem exceeds {MAX_POSTMORTEM_BYTES} bytes limit."
        raise ValueError(msg)
    if not markdown.strip():
        msg = "Postmortem content must not be empty."
        raise ValueError(msg)

    redacted_md, _ = redact_sensitive_text(markdown)
    target_dir.mkdir(parents=True, exist_ok=True)
    final_path = (target_dir / f"{safe_id}.md").resolve()
    if final_path.parent != target_dir.resolve():
        msg = "Path traversal detected in postmortem doc_id."
        raise ValueError(msg)

    chunks, redactions_in_chunks, origin = chunk_markdown_postmortem(
        final_path,
        raw_override=markdown,
        trust_level=trust_level,
    )
    # Persist ONLY redacted text on disk so secrets never rest in runtime storage.
    tmp_path = final_path.with_suffix(".md.tmp")
    tmp_path.write_text(redacted_md.rstrip() + "\n", encoding="utf-8", newline="\n")
    tmp_path.replace(final_path)

    quarantined = sum(1 for c in chunks if c.prompt_injection_flagged)
    indexed = len(chunks) - quarantined
    receipt = PostmortemIngestReceipt(
        doc_id=chunks[0].doc_id if chunks else safe_id,
        stored_path=final_path.as_posix(),
        integrity_sha256=sha256_bytes(redacted_md.encode("utf-8")),
        total_chunks=len(chunks),
        indexed_chunks=indexed,
        quarantined_chunks=quarantined,
        redactions_applied=redactions_in_chunks,
        trust_level=trust_level,
        origin=origin,
    )
    return chunks, receipt


def load_postmortem_chunks(directories: list[Path]) -> list[KnowledgeChunk]:
    """Load and chunk all Markdown postmortems from one or more directories."""
    chunks: list[KnowledgeChunk] = []
    for directory in directories:
        if not directory.exists():
            continue
        for md in sorted(directory.glob("*.md")):
            if md.name.upper() == "README.MD":
                continue
            doc_chunks, _, _ = chunk_markdown_postmortem(md)
            chunks.extend(doc_chunks)
    return chunks


def build_postmortem_index(directories: list[Path]) -> HybridKnowledgeIndex:
    """Build a HybridKnowledgeIndex over all postmortem directories."""
    return HybridKnowledgeIndex(load_postmortem_chunks(directories))
