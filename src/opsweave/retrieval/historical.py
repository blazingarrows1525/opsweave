"""Leakage-free historical incident knowledge index builder (Experiment E7)."""

from __future__ import annotations

import pandas as pd

from opsweave.common.redaction import redact_sensitive_text
from opsweave.common.security import sha256_bytes
from opsweave.retrieval.hybrid import HybridKnowledgeIndex, KnowledgeChunk


def build_historical_incident_chunks(
    multimodal_features_df: pd.DataFrame,
    *,
    allowed_incident_ids: set[str],
    dataset_version: str,
) -> list[KnowledgeChunk]:
    """Build compact redacted historical-incident chunks strictly from allowed training cases.

    Leakage rule: ``allowed_incident_ids`` MUST exclude the target/test incident and its
    fault-repetition event group before calling this function.
    """
    sub = multimodal_features_df[
        multimodal_features_df["incident_id"].astype(str).isin(allowed_incident_ids)
    ]
    chunks: list[KnowledgeChunk] = []
    for inc_id, g in sub.groupby("incident_id", sort=True):
        inc_str = str(inc_id)
        pos = g[g["_label"] == 1]
        if pos.empty:
            continue
        gt_row = pos.iloc[0]
        gt_svc = str(gt_row["candidate_service_id"])
        fault = str(gt_row["_fault"])
        top_metrics = (
            g.sort_values("cusum_max", ascending=False)["candidate_service_id"]
            .head(3)
            .astype(str)
            .tolist()
        )
        top_logs = (
            g.sort_values("log_template_jsd", ascending=False)["candidate_service_id"]
            .head(2)
            .astype(str)
            .tolist()
        )
        top_traces = (
            g.sort_values("trace_self_p95_log_ratio", ascending=False)["candidate_service_id"]
            .head(2)
            .astype(str)
            .tolist()
        )
        summary = (
            f"Historical incident {inc_str} | confirmed fault={fault} | "
            f"root_cause_service={gt_svc} | top_metric_cusum={', '.join(top_metrics)} | "
            f"top_log_jsd={', '.join(top_logs)} | top_trace_self_p95={', '.join(top_traces)} | "
            f"gt_cusum={float(gt_row.get('cusum_max', 0.0)):.2f} | "
            f"gt_ewma={float(gt_row.get('ewma_max', 0.0)):.2f} | "
            f"gt_log_jsd={float(gt_row.get('log_template_jsd', 0.0)):.3f} | "
            f"gt_trace_self_p95_lr={float(gt_row.get('trace_self_p95_log_ratio', 0.0)):.3f}"
        )
        clean, _ = redact_sensitive_text(summary)
        digest = sha256_bytes(clean.encode("utf-8"))
        tags = frozenset(
            {fault.lower(), gt_svc.lower(), gt_svc.split(":", 1)[-1].lower(), "historical"}
        )
        chunks.append(
            KnowledgeChunk(
                chunk_id=f"hist:{inc_str}",
                doc_id=inc_str,
                version=dataset_version,
                title=f"Historical Incident {inc_str}",
                section="summary",
                source_uri=f"experiments/fusion/{dataset_version}/multimodal_features.parquet",
                line_start=1,
                line_end=1,
                text=clean,
                tags=tags,
                source_type="historical_incident",
                trust_level="analyst_feedback",
                integrity_sha256=digest,
                prompt_injection_flagged=False,
            )
        )
    return chunks


def build_combined_knowledge_index(
    runbook_chunks: list[KnowledgeChunk],
    historical_chunks: list[KnowledgeChunk],
) -> HybridKnowledgeIndex:
    """Create a unified hybrid index preserving source_type separation for filtering."""
    return HybridKnowledgeIndex([*runbook_chunks, *historical_chunks])
