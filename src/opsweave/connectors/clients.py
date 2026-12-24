"""Strictly read-only HTTP GET connectors for Prometheus, Loki, Tempo, and Jaeger."""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime
from typing import Any

import httpx

from opsweave.common.redaction import redact_sensitive_text
from opsweave.connectors.config import ConnectorConfig, resolve_token
from opsweave.connectors.snapshot import LogEvent, SpanEvent, TelemetrySnapshot

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _auth_headers(token_env: str) -> dict[str, str]:
    tok = resolve_token(token_env)
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def _service_from_labels(labels: dict[str, Any]) -> str:
    for key in ("service", "service_name", "app", "kubernetes_app", "container", "job"):
        val = labels.get(key)
        if val:
            return str(val).strip()
    return "unknown"


def _metric_name_from_labels(labels: dict[str, Any]) -> str:
    name = str(labels.get("__name__", "") or "value").strip()
    return name or "value"


def _otlp_attr(attrs: list[dict[str, Any]], key: str) -> str | None:
    for item in attrs:
        if item.get("key") == key:
            val = item.get("value") or {}
            if "stringValue" in val:
                return str(val["stringValue"])
            if "intValue" in val:
                return str(val["intValue"])
    return None


def _parse_prom_result(
    payload: dict[str, Any],
    *,
    source_ref: str,
) -> tuple[dict[str, list[tuple[float, float]]], int]:
    out: dict[str, list[tuple[float, float]]] = {}
    skipped = 0
    for series in (payload.get("data") or {}).get("result") or []:
        labels = series.get("metric") or {}
        svc = _service_from_labels(labels)
        mname = _metric_name_from_labels(labels)
        # Keep distinct label sets separate when multiple instances/metrics share a name
        extra = ",".join(
            f"{k}={labels[k]}"
            for k in sorted(labels)
            if k not in ("__name__", "service", "service_name", "app", "job", "instance")
        )
        key = f"{svc}:{mname}" if not extra else f"{svc}:{mname}[{extra}]"
        pts: list[tuple[float, float]] = []
        for pair in series.get("values") or []:
            try:
                t_val = float(pair[0])
                v_val = float(pair[1])
                if not math.isfinite(t_val):
                    skipped += 1
                    continue
                pts.append((t_val, v_val))
            except (TypeError, ValueError, IndexError):
                skipped += 1
        if pts:
            pts.sort(key=lambda p: p[0])
            existing = out.setdefault(key, [])
            existing.extend(pts)
            existing.sort(key=lambda p: p[0])
    return out, skipped


def fetch_prometheus_range(
    cfg: ConnectorConfig,
    *,
    start_s: float,
    end_s: float,
    query: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> tuple[dict[str, list[tuple[float, float]]], int]:
    """Fetch metric series from Prometheus/VictoriaMetrics ``/api/v1/query_range``."""
    if not cfg.prom_url:
        return {}, 0
    span = max(1.0, end_s - start_s)
    step_s = max(1, math.ceil(span / max(1, cfg.max_points)))
    q = query or cfg.prom_query
    with httpx.Client(timeout=cfg.timeout_s, transport=transport) as client:
        resp = client.get(
            f"{cfg.prom_url}/api/v1/query_range",
            params={
                "query": q,
                "start": f"{start_s:.3f}",
                "end": f"{end_s:.3f}",
                "step": f"{step_s}s",
            },
            headers=_auth_headers(cfg.prom_token_env),
        )
        resp.raise_for_status()
        payload = resp.json()
    if payload.get("status") == "error":
        msg = f"Prometheus query error: {payload.get('error', 'unknown')}"
        raise RuntimeError(msg)
    return _parse_prom_result(payload, source_ref=f"prometheus:{cfg.prom_url}")


def _guess_level(line: str, labels: dict[str, Any]) -> str:
    lvl = str(labels.get("level") or labels.get("severity") or "").strip().lower()
    if lvl:
        return lvl
    low = line.lower()
    for token in ("fatal", "critical", "error", "warn", "info", "debug"):
        if f" {token}" in low or low.startswith(token) or f'"{token}"' in low or f"={token}" in low:
            return token
    return ""


def fetch_loki_range(
    cfg: ConnectorConfig,
    *,
    start_s: float,
    end_s: float,
    query: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[LogEvent], int, int]:
    """Fetch and redact log entries from Loki ``/loki/api/v1/query_range``."""
    if not cfg.loki_url:
        return [], 0, 0
    q = query or cfg.loki_query
    with httpx.Client(timeout=cfg.timeout_s, transport=transport) as client:
        resp = client.get(
            f"{cfg.loki_url}/loki/api/v1/query_range",
            params={
                "query": q,
                "start": str(int(start_s * 1e9)),
                "end": str(int(end_s * 1e9)),
                "limit": str(cfg.max_logs),
                "direction": "forward",
            },
            headers=_auth_headers(cfg.loki_token_env),
        )
        resp.raise_for_status()
        payload = resp.json()
    logs: list[LogEvent] = []
    redactions = 0
    skipped = 0
    for stream in (payload.get("data") or {}).get("result") or []:
        labels = stream.get("stream") or {}
        svc = _service_from_labels(labels)
        for pair in stream.get("values") or []:
            try:
                ts_ns = int(pair[0])
                raw_line = _ANSI_RE.sub("", str(pair[1]))
            except (TypeError, ValueError, IndexError):
                skipped += 1
                continue
            clean, tags = redact_sensitive_text(raw_line)
            redactions += len(tags)
            logs.append(
                LogEvent(
                    time_s=ts_ns / 1e9,
                    service=svc,
                    level=_guess_level(clean, labels),
                    message=clean[:500],
                    source_ref=f"loki:{svc}",
                )
            )
    logs.sort(key=lambda r: r.time_s)
    return logs, redactions, skipped


def _parse_otlp_batches(doc: dict[str, Any], *, source_ref: str) -> list[SpanEvent]:
    """Parse OTLP ``resourceSpans`` or Tempo ``batches`` into SpanEvent records."""
    spans: list[SpanEvent] = []
    groups = doc.get("resourceSpans") or doc.get("batches") or []
    for rs in groups:
        r_attrs = (rs.get("resource") or {}).get("attributes") or []
        svc = _otlp_attr(r_attrs, "service.name") or "unknown"
        scope_groups = rs.get("scopeSpans") or rs.get("instrumentationLibrarySpans") or []
        for ss in scope_groups:
            for sp in ss.get("spans") or []:
                s_ns = float(sp.get("startTimeUnixNano", 0) or 0)
                e_ns = float(sp.get("endTimeUnixNano", s_ns) or s_ns)
                dur_ms = max(0.001, (e_ns - s_ns) / 1e6)
                status = sp.get("status")
                has_code = isinstance(status, dict) and ("code" in status)
                code_val = status.get("code") if isinstance(status, dict) else None
                is_err = code_val in (2, "STATUS_CODE_ERROR", "ERROR")
                spans.append(
                    SpanEvent(
                        time_s=s_ns / 1e9,
                        service=svc,
                        duration_ms=dur_ms,
                        is_error=is_err,
                        has_status_code=has_code,
                        span_id=str(sp.get("spanId", "")),
                        parent_span_id=str(sp.get("parentSpanId", "")),
                        source_ref=source_ref,
                    )
                )
    return spans


def fetch_tempo_spans(
    cfg: ConnectorConfig,
    *,
    start_s: float,
    end_s: float,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[SpanEvent], int]:
    """Fetch OTLP trace spans via Tempo ``/api/search`` and ``/api/traces/{id}``."""
    if not cfg.tempo_url:
        return [], 0
    headers = _auth_headers(cfg.tempo_token_env)
    spans: list[SpanEvent] = []
    skipped = 0
    with httpx.Client(timeout=cfg.timeout_s, transport=transport) as client:
        s_resp = client.get(
            f"{cfg.tempo_url}/api/search",
            params={
                "start": str(int(start_s)),
                "end": str(int(end_s)),
                "limit": str(cfg.max_traces),
            },
            headers=headers,
        )
        s_resp.raise_for_status()
        traces = s_resp.json().get("traces") or []
        for entry in traces[: cfg.max_traces]:
            tid = str(entry.get("traceID", "")).strip()
            if not tid:
                skipped += 1
                continue
            t_resp = client.get(f"{cfg.tempo_url}/api/traces/{tid}", headers=headers)
            if t_resp.status_code != 200:
                skipped += 1
                continue
            spans.extend(_parse_otlp_batches(t_resp.json(), source_ref=f"tempo:{tid}"))
    spans.sort(key=lambda sp: sp.time_s)
    return spans, skipped


def fetch_jaeger_spans(
    cfg: ConnectorConfig,
    *,
    start_s: float,
    end_s: float,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[SpanEvent], int]:
    """Fetch spans from Jaeger ``/api/services`` + ``/api/traces``."""
    if not cfg.jaeger_url:
        return [], 0
    headers = _auth_headers(cfg.jaeger_token_env)
    spans: list[SpanEvent] = []
    skipped = 0
    seen_traces: set[str] = set()
    with httpx.Client(timeout=cfg.timeout_s, transport=transport) as client:
        services = list(cfg.jaeger_services)
        if not services:
            svc_resp = client.get(f"{cfg.jaeger_url}/api/services", headers=headers)
            svc_resp.raise_for_status()
            services = [str(s) for s in (svc_resp.json().get("data") or [])]
        for svc in services:
            t_resp = client.get(
                f"{cfg.jaeger_url}/api/traces",
                params={
                    "service": svc,
                    "start": str(int(start_s * 1e6)),
                    "end": str(int(end_s * 1e6)),
                    "limit": str(cfg.max_traces),
                },
                headers=headers,
            )
            if t_resp.status_code != 200:
                skipped += 1
                continue
            for trace in t_resp.json().get("data") or []:
                tid = str(trace.get("traceID", ""))
                if tid in seen_traces:
                    continue
                seen_traces.add(tid)
                procs = trace.get("processes") or {}
                for sp in trace.get("spans") or []:
                    proc = procs.get(sp.get("processID", ""), {})
                    sp_svc = str(proc.get("serviceName") or svc)
                    tags = {str(t.get("key")): t.get("value") for t in (sp.get("tags") or [])}
                    has_code = (
                        "error" in tags or "otel.status_code" in tags or "http.status_code" in tags
                    )
                    is_err = (
                        tags.get("error") is True
                        or str(tags.get("error", "")).lower() == "true"
                        or str(tags.get("otel.status_code", "")).upper() == "ERROR"
                    )
                    parent_id = ""
                    for ref in sp.get("references") or []:
                        if ref.get("refType") == "CHILD_OF":
                            parent_id = str(ref.get("spanID", ""))
                            break
                    start_us = float(sp.get("startTime", 0) or 0)
                    dur_us = float(sp.get("duration", 1000) or 1000)
                    spans.append(
                        SpanEvent(
                            time_s=start_us / 1e6,
                            service=sp_svc,
                            duration_ms=max(0.001, dur_us / 1e3),
                            is_error=is_err,
                            has_status_code=has_code,
                            span_id=str(sp.get("spanID", "")),
                            parent_span_id=parent_id,
                            source_ref=f"jaeger:{tid}",
                        )
                    )
    spans.sort(key=lambda sp: sp.time_s)
    return spans, skipped


def fetch_live_snapshot(
    cfg: ConnectorConfig,
    *,
    start_s: float,
    end_s: float,
    transport: httpx.BaseTransport | None = None,
) -> TelemetrySnapshot:
    """Query every configured read-only backend and return one normalized TelemetrySnapshot."""
    backends = cfg.configured_backends()
    if not backends:
        msg = (
            "No live connectors configured. Set OPSWEAVE_PROM_URL / OPSWEAVE_LOKI_URL / "
            "OPSWEAVE_TEMPO_URL / OPSWEAVE_JAEGER_URL or pass --config / --prom-url."
        )
        raise ValueError(msg)

    metrics: dict[str, list[tuple[float, float]]] = {}
    logs: list[LogEvent] = []
    spans: list[SpanEvent] = []
    refs: list[str] = []
    warnings: list[str] = []
    redactions = 0
    skipped = 0

    if cfg.prom_url:
        m_out, m_skip = fetch_prometheus_range(
            cfg, start_s=start_s, end_s=end_s, transport=transport
        )
        metrics.update(m_out)
        skipped += m_skip
        refs.append(f"prometheus:{cfg.prom_url}")
    if cfg.loki_url:
        l_out, l_red, l_skip = fetch_loki_range(
            cfg, start_s=start_s, end_s=end_s, transport=transport
        )
        logs.extend(l_out)
        redactions += l_red
        skipped += l_skip
        refs.append(f"loki:{cfg.loki_url}")
    if cfg.tempo_url:
        t_out, t_skip = fetch_tempo_spans(cfg, start_s=start_s, end_s=end_s, transport=transport)
        spans.extend(t_out)
        skipped += t_skip
        refs.append(f"tempo:{cfg.tempo_url}")
    if cfg.jaeger_url:
        j_out, j_skip = fetch_jaeger_spans(cfg, start_s=start_s, end_s=end_s, transport=transport)
        spans.extend(j_out)
        skipped += j_skip
        refs.append(f"jaeger:{cfg.jaeger_url}")

    if skipped:
        warnings.append(f"malformed_or_failed_items_skipped:{skipped}")
    return TelemetrySnapshot(
        system_id=cfg.system_id,
        source_kind="live",
        source_refs=refs,
        metrics=metrics,
        logs=logs,
        spans=spans,
        warnings=warnings,
        redactions_applied=redactions,
        malformed_rows_skipped=skipped,
    )


def parse_timestamp_s(raw: str | float | int) -> float:
    """Parse epoch seconds/ms/us/ns or ISO-8601 UTC string into epoch seconds."""
    if isinstance(raw, (int, float)):
        val = float(raw)
    else:
        text = raw.strip()
        try:
            val = float(text)
        except ValueError:
            iso = text.replace("Z", "+00:00")
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt.timestamp()
    mag = abs(val)
    if mag > 1e17:
        return val * 1e-9
    if mag > 1e14:
        return val * 1e-6
    if mag > 1e11:
        return val * 1e-3
    return val
