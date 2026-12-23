"""Leakage-free historical incident knowledge index builder (Experiment E7)."""

from __future__ import annotations

import pandas as pd

from opsweave.common.redaction import redact_sensitive_text
from opsweave.common.security import sha256_bytes
from opsweave.retrieval.hybrid import HybridKnowledgeIndex, KnowledgeChunk

_METRIC_FAMILY_COLS: tuple[tuple[str, str], ...] = (
    ("rz_cpu", "sig_metric_cpu"),
    ("rz_mem", "sig_metric_mem"),
    ("rz_load", "sig_metric_load"),
    ("rz_latency", "sig_metric_latency"),
    ("rz_error", "sig_metric_error"),
    ("rz_latency_50", "sig_metric_p50"),
    ("rz_latency_90", "sig_metric_p90"),
    ("rz_workload", "sig_metric_workload"),
)


def extract_unsupervised_anomaly_signature(case_df: pd.DataFrame) -> list[str]:
    """Compute discrete, label-free anomaly regime tokens from one incident's features.

    Strictly uses observed telemetry values (NO ``_fault`` or ``_label`` columns) so the
    exact same function can be called on unseen target incidents at retrieval time.
    """
    if case_df.empty:
        return []
    tokens: list[str] = []
    # Dominant metric families across all candidate services (peak |robust z-score|)
    fam_scores: list[tuple[float, str]] = []
    for col, tok in _METRIC_FAMILY_COLS:
        if col in case_df.columns:
            val = float(case_df[col].abs().max())
            if val >= 2.0:
                fam_scores.append((val, tok))
    fam_scores.sort(key=lambda x: -x[0])
    for _val, tok in fam_scores[:2]:
        tokens.append(tok)
    if fam_scores:
        top_v = fam_scores[0][0]
        if top_v >= 15.0:
            tokens.append("sig_metric_extreme")
        elif top_v >= 6.0:
            tokens.append("sig_metric_high")
        else:
            tokens.append("sig_metric_moderate")
    else:
        tokens.append("sig_metric_mild")

    # Log regime tokens (Drain3 template JSD, error delta, unseen template ratio)
    if "has_logs" in case_df.columns and float(case_df["has_logs"].max()) > 0:
        jsd_max = (
            float(case_df["log_template_jsd"].max())
            if "log_template_jsd" in case_df.columns
            else 0.0
        )
        err_d = (
            float(case_df["log_err_rate_delta"].max())
            if "log_err_rate_delta" in case_df.columns
            else 0.0
        )
        unseen = (
            float(case_df["log_unseen_template_ratio"].max())
            if "log_unseen_template_ratio" in case_df.columns
            else 0.0
        )
        if jsd_max >= 0.25:
            tokens.append("sig_log_jsd_high")
        elif jsd_max >= 0.08:
            tokens.append("sig_log_jsd_mod")
        else:
            tokens.append("sig_log_quiet")
        if err_d >= 0.05:
            tokens.append("sig_log_err_spike")
        elif err_d >= 0.005:
            tokens.append("sig_log_err_elevated")
        if unseen >= 0.05:
            tokens.append("sig_log_unseen_burst")
    else:
        tokens.append("sig_log_absent")

    # Trace regime tokens (self p95 latency log-ratio, error-rate delta)
    if "has_traces" in case_df.columns and float(case_df["has_traces"].max()) > 0:
        t_lr = (
            float(case_df["trace_self_p95_log_ratio"].max())
            if "trace_self_p95_log_ratio" in case_df.columns
            else 0.0
        )
        t_err = (
            float(case_df["trace_error_rate_delta"].max())
            if "trace_error_rate_delta" in case_df.columns
            else 0.0
        )
        if t_lr >= 0.8:
            tokens.append("sig_trace_lat_high")
        elif t_lr >= 0.25:
            tokens.append("sig_trace_lat_mod")
        else:
            tokens.append("sig_trace_lat_quiet")
        if t_err >= 0.05:
            tokens.append("sig_trace_err_spike")
        elif t_err >= 0.005:
            tokens.append("sig_trace_err_elevated")
    else:
        tokens.append("sig_trace_absent")

    # Agreement check between top CUSUM and top trace/log entity
    if "cusum_max" in case_df.columns and float(case_df["cusum_max"].max()) > 0:
        top_m = str(
            case_df.sort_values("cusum_max", ascending=False)["candidate_service_id"].iloc[0]
        )
        if (
            "log_template_jsd" in case_df.columns
            and float(case_df["log_template_jsd"].max()) >= 0.08
        ):
            top_l = str(
                case_df.sort_values("log_template_jsd", ascending=False)[
                    "candidate_service_id"
                ].iloc[0]
            )
            tokens.append("sig_agree_ml" if top_m == top_l else "sig_disagree_ml")
        if (
            "trace_self_p95_log_ratio" in case_df.columns
            and float(case_df["trace_self_p95_log_ratio"].max()) >= 0.25
        ):
            top_t = str(
                case_df.sort_values("trace_self_p95_log_ratio", ascending=False)[
                    "candidate_service_id"
                ].iloc[0]
            )
            tokens.append("sig_agree_mt" if top_m == top_t else "sig_disagree_mt")
    return tokens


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
        sig_tokens = extract_unsupervised_anomaly_signature(g)
        summary = (
            f"Historical incident {inc_str} | confirmed fault={fault} | "
            f"root_cause_service={gt_svc} | top_metric_cusum={', '.join(top_metrics)} | "
            f"top_log_jsd={', '.join(top_logs)} | top_trace_self_p95={', '.join(top_traces)} | "
            f"signatures={' '.join(sig_tokens)} | "
            f"gt_cusum={float(gt_row.get('cusum_max', 0.0)):.2f} | "
            f"gt_ewma={float(gt_row.get('ewma_max', 0.0)):.2f} | "
            f"gt_log_jsd={float(gt_row.get('log_template_jsd', 0.0)):.3f} | "
            f"gt_trace_self_p95_lr={float(gt_row.get('trace_self_p95_log_ratio', 0.0)):.3f}"
        )
        clean, _ = redact_sensitive_text(summary)
        digest = sha256_bytes(clean.encode("utf-8"))
        tags = frozenset(
            {
                fault.lower(),
                gt_svc.lower(),
                gt_svc.split(":", 1)[-1].lower(),
                "historical",
                *sig_tokens,
            }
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
