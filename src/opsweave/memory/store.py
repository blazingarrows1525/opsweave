"""Store and match past incidents by multimodal symptom fingerprint (zero vector DB)."""

from __future__ import annotations

import math
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from opsweave.common.redaction import redact_sensitive_text
from opsweave.common.security import sha256_bytes
from opsweave.diff.engine import DiffReport


class SymptomRecord(BaseModel):
    """One git-friendly Markdown incident fingerprint."""

    incident_id: str
    recorded_at_utc: str
    service_role: str = ""
    fault_label: str = ""
    fix_ref: str = ""
    summary: str = ""
    symptoms: list[str] = Field(default_factory=list)
    sha256: str
    path: str | None = None


class SimilarMatch(BaseModel):
    """One symptom-based match (service name is deliberately ignored per E7c)."""

    incident_id: str
    score: float
    shared_symptoms: list[str] = Field(default_factory=list)
    fault_label: str = ""
    fix_ref: str = ""
    summary: str = ""
    path: str | None = None


class SimilarReport(BaseModel):
    """Result of ``opsweave similar``."""

    query_symptoms: list[str] = Field(default_factory=list)
    matches: list[SimilarMatch] = Field(default_factory=list)
    is_causal: Literal[False] = False
    disclaimer: str = "Symptom similarity suggests analogies, not causal certainty."


def symptoms_from_diff(diff: DiffReport) -> list[str]:
    """Derive discrete, service-name-free multimodal symptom tokens from a DiffReport."""
    tokens: set[str] = set()
    if not diff.services:
        return []
    top_exc = max(s.metric_exceedance_rate for s in diff.services)
    top_rz = max(s.metric_max_robust_z for s in diff.services)
    if top_rz >= 15.0:
        tokens.add("sig_metric_extreme")
    elif top_rz >= 6.0:
        tokens.add("sig_metric_high")
    elif top_exc > 0.2:
        tokens.add("sig_metric_moderate")
    else:
        tokens.add("sig_metric_mild")

    # Dominant metric families (cpu/mem/load/latency/error/disk/network/workload)
    fam_map = (
        ("cpu", "sig_metric_cpu"),
        ("mem", "sig_metric_mem"),
        ("memory", "sig_metric_mem"),
        ("load", "sig_metric_load"),
        ("disk", "sig_metric_disk"),
        ("socket", "sig_metric_socket"),
        ("network", "sig_metric_network"),
        ("loss", "sig_metric_network"),
        ("latency", "sig_metric_latency"),
        ("duration", "sig_metric_latency"),
        ("error", "sig_metric_error"),
        ("workload", "sig_metric_workload"),
        ("request", "sig_metric_workload"),
    )
    fam_peaks: dict[str, float] = {}
    for svc in diff.services:
        for md in svc.metrics:
            if md.max_robust_z < 2.5 and md.exceedance_rate < 0.2:
                continue
            mlow = md.metric.lower()
            for kw, tok in fam_map:
                if kw in mlow:
                    fam_peaks[tok] = max(fam_peaks.get(tok, 0.0), md.max_robust_z)
                    break
    for tok, _val in sorted(fam_peaks.items(), key=lambda kv: -kv[1])[:2]:
        tokens.add(tok)

    if "logs" in diff.modalities_present:
        jsd = max(s.log_template_jsd for s in diff.services)
        err_d = max(s.log_err_delta for s in diff.services)
        unseen = max(s.log_unseen_ratio for s in diff.services)
        tokens.add(
            "sig_log_jsd_high"
            if jsd >= 0.25
            else ("sig_log_jsd_mod" if jsd >= 0.08 else "sig_log_quiet")
        )
        if err_d >= 0.05:
            tokens.add("sig_log_err_spike")
        elif err_d >= 0.01:
            tokens.add("sig_log_err_elevated")
        if unseen >= 0.05:
            tokens.add("sig_log_unseen_burst")
    else:
        tokens.add("sig_log_absent")

    if "traces" in diff.modalities_present:
        max_r = max((s.trace_p95_ratio or 1.0) for s in diff.services)
        t_lr = math.log(max(max_r, 1e-6))
        t_err = max(s.trace_err_delta for s in diff.services)
        tokens.add(
            "sig_trace_lat_high"
            if t_lr >= 0.8
            else ("sig_trace_lat_mod" if t_lr >= 0.25 else "sig_trace_lat_quiet")
        )
        if t_err >= 0.05:
            tokens.add("sig_trace_err_spike")
        elif t_err >= 0.01:
            tokens.add("sig_trace_err_elevated")
    else:
        tokens.add("sig_trace_absent")

    if diff.hard_silent_service:
        tokens.add("sig_hard_silent_drop")
    elif any(s.trace_peer_drop_frac >= 0.6 or s.log_peer_drop_frac >= 0.6 for s in diff.services):
        tokens.add("sig_peer_volume_drop")

    if any("logs_point_to" in d for d in diff.disagreements):
        tokens.add("sig_disagree_ml")
    if any("traces_point_to" in d for d in diff.disagreements):
        tokens.add("sig_disagree_mt")
    return sorted(tokens)


def _safe_slug(incident_id: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in incident_id)
    return cleaned.strip("-") or "incident"


def save_memory_record(
    store_dir: Path,
    *,
    incident_id: str,
    symptoms: list[str],
    summary: str,
    fault_label: str = "",
    fix_ref: str = "",
    service_role: str = "",
) -> SymptomRecord:
    """Redact and write one git-friendly Markdown fingerprint file."""
    store_dir.mkdir(parents=True, exist_ok=True)
    clean_sum, _ = redact_sensitive_text(summary.strip())
    clean_fix, _ = redact_sensitive_text(fix_ref.strip())
    uniq_sym = sorted({s.strip().lower() for s in symptoms if s.strip()})
    now_iso = datetime.now(tz=UTC).isoformat().replace("+00:00", "Z")
    front = {
        "incident_id": incident_id,
        "recorded_at_utc": now_iso,
        "service_role": service_role,
        "fault_label": fault_label,
        "fix_ref": clean_fix,
        "symptoms": uniq_sym,
    }
    body = f"---\n{yaml.safe_dump(front, sort_keys=False)}---\n\n{clean_sum}\n"
    digest = sha256_bytes(body.encode("utf-8"))
    out_path = store_dir / f"{_safe_slug(incident_id)}.md"
    out_path.write_text(body, encoding="utf-8", newline="\n")
    return SymptomRecord(
        incident_id=incident_id,
        recorded_at_utc=now_iso,
        service_role=service_role,
        fault_label=fault_label,
        fix_ref=clean_fix,
        summary=clean_sum,
        symptoms=uniq_sym,
        sha256=digest,
        path=str(out_path),
    )


def load_memory_records(store_dir: Path) -> list[SymptomRecord]:
    """Read all Markdown fingerprint files from ``store_dir``."""
    if not store_dir.exists():
        return []
    out: list[SymptomRecord] = []
    for fp in sorted(store_dir.glob("*.md")):
        raw = fp.read_text(encoding="utf-8")
        if not raw.startswith("---\n"):
            continue
        parts = raw.split("---\n", 2)
        if len(parts) < 3:
            continue
        meta = yaml.safe_load(parts[1]) or {}
        if not isinstance(meta, dict):
            continue
        syms = [str(s) for s in (meta.get("symptoms") or [])]
        if not syms:
            continue
        out.append(
            SymptomRecord(
                incident_id=str(meta.get("incident_id") or fp.stem),
                recorded_at_utc=str(meta.get("recorded_at_utc") or ""),
                service_role=str(meta.get("service_role") or ""),
                fault_label=str(meta.get("fault_label") or ""),
                fix_ref=str(meta.get("fix_ref") or ""),
                summary=parts[2].strip(),
                symptoms=syms,
                sha256=sha256_bytes(raw.encode("utf-8")),
                path=str(fp),
            )
        )
    return out


def find_similar_incidents(
    store_dir: Path,
    query_symptoms: list[str],
    *,
    top_k: int = 5,
    min_score: float = 0.2,
) -> SimilarReport:
    """Rank past incidents by IDF-weighted Jaccard overlap on symptom tokens only."""
    q_set = {s.strip().lower() for s in query_symptoms if s.strip()}
    records = load_memory_records(store_dir)
    if not q_set or not records:
        return SimilarReport(query_symptoms=sorted(q_set), matches=[])

    df: Counter[str] = Counter()
    for rec in records:
        for tok in set(rec.symptoms):
            df[tok] += 1
    n_docs = float(len(records))

    def _idf(tok: str) -> float:
        return math.log((n_docs + 1.0) / (df.get(tok, 0) + 1.0)) + 1.0

    matches: list[SimilarMatch] = []
    for rec in records:
        r_set = {s.lower() for s in rec.symptoms}
        inter = q_set & r_set
        if not inter:
            continue
        union = q_set | r_set
        score = sum(_idf(t) for t in inter) / sum(_idf(t) for t in union)
        if score >= min_score:
            matches.append(
                SimilarMatch(
                    incident_id=rec.incident_id,
                    score=round(score, 4),
                    shared_symptoms=sorted(inter),
                    fault_label=rec.fault_label,
                    fix_ref=rec.fix_ref,
                    summary=rec.summary,
                    path=rec.path,
                )
            )
    matches.sort(key=lambda m: (-m.score, m.incident_id))
    return SimilarReport(query_symptoms=sorted(q_set), matches=matches[:top_k])
