"""Load normalized TelemetrySnapshot objects from CSV/Parquet/JSONL/OTLP/Prometheus files."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

from opsweave.common.redaction import redact_sensitive_text
from opsweave.connectors.clients import _otlp_attr, _parse_otlp_batches, _parse_prom_result
from opsweave.connectors.snapshot import LogEvent, SpanEvent, TelemetrySnapshot
from opsweave.ingestion.generic.adapter import _read_metrics, _read_table, _split_service_metric


def _normalize_epoch_series(raw_times: pd.Series) -> tuple[list[float], bool]:
    nums = pd.to_numeric(raw_times, errors="coerce")
    valid = nums.dropna()
    if valid.empty:
        return [float(i) for i in range(len(raw_times))], False
    mag = float(valid.abs().max())
    scale = 1e-9 if mag > 1e17 else (1e-6 if mag > 1e14 else (1e-3 if mag > 1e11 else 1.0))
    out: list[float] = []
    for i, val in enumerate(nums):
        out.append(float(val) * scale if pd.notna(val) and math.isfinite(float(val)) else float(i))
    return out, True


def load_snapshot_from_files(
    *,
    system_id: str = "app",
    metrics_path: Path | None = None,
    logs_path: Path | None = None,
    traces_path: Path | None = None,
    prom_path: Path | None = None,
    otlp_spans_path: Path | None = None,
    otlp_logs_path: Path | None = None,
) -> TelemetrySnapshot:
    """Build a TelemetrySnapshot from any combination of CSV/Parquet/JSONL/Prom/OTLP files."""
    metrics: dict[str, list[tuple[float, float]]] = {}
    logs: list[LogEvent] = []
    spans: list[SpanEvent] = []
    refs: list[str] = []
    warnings: list[str] = []
    redactions = 0
    skipped = 0

    if metrics_path is not None:
        mdf, time_col = _read_metrics(metrics_path)
        refs.append(metrics_path.name)
        if time_col is not None:
            t_vals, _ = _normalize_epoch_series(mdf[time_col])
        else:
            t_vals = [float(i) for i in range(len(mdf))]
            warnings.append("metrics_missing_time_column_using_row_index")
        for col in mdf.columns:
            if col == time_col:
                continue
            svc, mname = _split_service_metric(str(col))
            vals = pd.to_numeric(mdf[col], errors="coerce").tolist()
            pts = sorted(
                (t_vals[i], float(v))
                for i, v in enumerate(vals)
                if pd.notna(v) and math.isfinite(float(v))
            )
            if pts:
                metrics[f"{svc}:{mname}"] = pts

    if prom_path is not None:
        doc = json.loads(prom_path.read_text(encoding="utf-8"))
        p_metrics, p_skip = _parse_prom_result(doc, source_ref=prom_path.name)
        for k, pts in p_metrics.items():
            metrics.setdefault(k, []).extend(pts)
            metrics[k].sort(key=lambda p: p[0])
        skipped += p_skip
        refs.append(prom_path.name)

    if logs_path is not None:
        ldf = _read_table(logs_path)
        refs.append(logs_path.name)
        if not ldf.empty and "service" in ldf.columns:
            msg_col = "message" if "message" in ldf.columns else str(ldf.columns[-1])
            sev_col = "level" if "level" in ldf.columns else None
            t_col = next((c for c in ("time", "timestamp", "ts") if c in ldf.columns), None)
            t_list, _ = (
                _normalize_epoch_series(ldf[t_col])
                if t_col is not None
                else ([float(i) for i in range(len(ldf))], False)
            )
            for i, row in enumerate(ldf.itertuples(index=False)):
                rdict: dict[str, Any] = row._asdict()
                svc = str(rdict.get("service", "") or "unknown").strip()
                raw_msg = str(rdict.get(msg_col, "") or "")
                clean, tags = redact_sensitive_text(raw_msg)
                redactions += len(tags)
                lvl = str(rdict.get(sev_col, "") or "").lower() if sev_col else ""
                logs.append(
                    LogEvent(
                        time_s=t_list[i],
                        service=svc,
                        level=lvl,
                        message=clean[:500],
                        source_ref=logs_path.name,
                    )
                )
        logs.sort(key=lambda r: r.time_s)

    if otlp_logs_path is not None:
        doc = json.loads(otlp_logs_path.read_text(encoding="utf-8"))
        refs.append(otlp_logs_path.name)
        for rl in doc.get("resourceLogs") or []:
            svc_opt = _otlp_attr((rl.get("resource") or {}).get("attributes") or [], "service.name")
            svc_name = svc_opt or "unknown"
            for sl in rl.get("scopeLogs") or []:
                for lr in sl.get("logRecords") or []:
                    t_s = float(lr.get("timeUnixNano", 0) or 0) / 1e9
                    raw_msg = str((lr.get("body") or {}).get("stringValue", ""))
                    clean, tags = redact_sensitive_text(raw_msg)
                    redactions += len(tags)
                    logs.append(
                        LogEvent(
                            time_s=t_s,
                            service=svc_name,
                            level=str(lr.get("severityText", "")).lower(),
                            message=clean[:500],
                            source_ref=otlp_logs_path.name,
                        )
                    )
        logs.sort(key=lambda r: r.time_s)

    if traces_path is not None:
        tdf = _read_table(traces_path)
        refs.append(traces_path.name)
        if not tdf.empty and "service" in tdf.columns and "duration_ms" in tdf.columns:
            t_col = next((c for c in ("time", "timestamp", "ts") if c in tdf.columns), None)
            t_list, _ = (
                _normalize_epoch_series(tdf[t_col])
                if t_col is not None
                else ([float(i) for i in range(len(tdf))], False)
            )
            has_status = (
                "status" in tdf.columns or "status_code" in tdf.columns or "error" in tdf.columns
            )
            for i, row in enumerate(tdf.itertuples(index=False)):
                rdict = row._asdict()
                svc = str(rdict.get("service", "") or "unknown").strip()
                dur_raw = pd.to_numeric(rdict.get("duration_ms"), errors="coerce")
                if pd.isna(dur_raw):
                    skipped += 1
                    continue
                is_err = False
                if "error" in rdict and rdict["error"] is not None:
                    is_err = str(rdict["error"]).lower() in ("true", "1", "yes")
                elif "status" in rdict and rdict["status"] is not None:
                    st = str(rdict["status"]).lower()
                    is_err = st in ("error", "2", "status_code_error") or st.startswith("5")
                elif "status_code" in rdict and rdict["status_code"] is not None:
                    st_c = str(rdict["status_code"]).lower()
                    is_err = st_c in ("error", "2", "status_code_error") or st_c.startswith("5")
                spans.append(
                    SpanEvent(
                        time_s=t_list[i],
                        service=svc,
                        duration_ms=max(0.001, float(dur_raw)),
                        is_error=is_err,
                        has_status_code=has_status,
                        span_id=str(rdict.get("span_id", "") or ""),
                        parent_span_id=str(rdict.get("parent_span_id", "") or ""),
                        source_ref=traces_path.name,
                    )
                )
        spans.sort(key=lambda sp: sp.time_s)

    if otlp_spans_path is not None:
        doc = json.loads(otlp_spans_path.read_text(encoding="utf-8"))
        refs.append(otlp_spans_path.name)
        spans.extend(_parse_otlp_batches(doc, source_ref=otlp_spans_path.name))
        spans.sort(key=lambda sp: sp.time_s)

    return TelemetrySnapshot(
        system_id=system_id,
        source_kind="file",
        source_refs=refs,
        metrics=metrics,
        logs=logs,
        spans=spans,
        warnings=warnings,
        redactions_applied=redactions,
        malformed_rows_skipped=skipped,
    )


def split_snapshot_at(
    snap: TelemetrySnapshot,
    split_time_s: float | None = None,
) -> tuple[TelemetrySnapshot, TelemetrySnapshot, float]:
    """Split a single TelemetrySnapshot into (before, after, split_time_s)."""
    all_ts: list[float] = []
    for pts in snap.metrics.values():
        all_ts.extend(p[0] for p in pts)
    all_ts.extend(r.time_s for r in snap.logs)
    all_ts.extend(sp.time_s for sp in snap.spans)
    if not all_ts:
        return (
            snap.model_copy(update={"metrics": {}, "logs": [], "spans": []}),
            snap.model_copy(update={"metrics": {}, "logs": [], "spans": []}),
            0.0,
        )
    all_ts.sort()
    cut = split_time_s if split_time_s is not None else all_ts[len(all_ts) // 2]
    b_metrics = {k: [p for p in v if p[0] < cut] for k, v in snap.metrics.items()}
    a_metrics = {k: [p for p in v if p[0] >= cut] for k, v in snap.metrics.items()}
    b_metrics = {k: v for k, v in b_metrics.items() if v}
    a_metrics = {k: v for k, v in a_metrics.items() if v}
    before = TelemetrySnapshot(
        system_id=snap.system_id,
        source_kind=snap.source_kind,
        source_refs=list(snap.source_refs),
        metrics=b_metrics,
        logs=[r for r in snap.logs if r.time_s < cut],
        spans=[sp for sp in snap.spans if sp.time_s < cut],
        warnings=list(snap.warnings),
        redactions_applied=snap.redactions_applied,
        malformed_rows_skipped=snap.malformed_rows_skipped,
    )
    after = TelemetrySnapshot(
        system_id=snap.system_id,
        source_kind=snap.source_kind,
        source_refs=list(snap.source_refs),
        metrics=a_metrics,
        logs=[r for r in snap.logs if r.time_s >= cut],
        spans=[sp for sp in snap.spans if sp.time_s >= cut],
        warnings=list(snap.warnings),
        redactions_applied=0,
        malformed_rows_skipped=0,
    )
    return before, after, cut
