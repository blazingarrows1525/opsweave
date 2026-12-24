"""OpenTelemetry OTLP/JSON (resourceSpans / resourceLogs) & Prometheus query_range adapter."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from opsweave.common.redaction import detect_prompt_injection_signals
from opsweave.ingestion.generic.adapter import _service_cusum, max_exceedance, merge_exceedance


def _otlp_attr(attrs: list[dict[str, Any]], key: str) -> str | None:
    for item in attrs:
        if item.get("key") == key:
            val = item.get("value") or {}
            if "stringValue" in val:
                return str(val["stringValue"])
            if "intValue" in val:
                return str(val["intValue"])
    return None


def parse_prometheus_query_range(
    prom_path: Path,
    *,
    alert_time: float | None = None,
    system_id: str = "otel",
    exceedance: dict[str, tuple[int, int]] | None = None,
    meta: dict[str, float] | None = None,
) -> dict[str, tuple[float, float]]:
    """Parse Prometheus HTTP ``/api/v1/query_range`` JSON into per-service (CUSUM, EWMA).

    Post-alert exceedance counts are accumulated into ``exceedance`` when it is given.
    """
    doc = json.loads(prom_path.read_text(encoding="utf-8"))
    out: dict[str, tuple[float, float]] = {}
    for series in (doc.get("data") or {}).get("result") or []:
        metric = series.get("metric") or {}
        svc = (
            metric.get("service")
            or metric.get("service_name")
            or metric.get("app")
            or metric.get("job")
            or "unknown"
        )
        svc_id = f"{system_id}:{svc}" if ":" not in str(svc) else str(svc)
        pts = series.get("values") or []
        if len(pts) < 4:
            continue
        ts_arr = np.asarray([float(p[0]) for p in pts], dtype="float64")
        v_arr = np.asarray([float(p[1]) for p in pts], dtype="float64")
        order = np.argsort(ts_arr)
        ts_arr, v_arr = ts_arr[order], v_arr[order]
        base_len = int(np.sum(ts_arr < alert_time)) if alert_time is not None else len(v_arr) // 2
        c_max, e_max = _service_cusum(v_arr, base_len)
        if meta is not None and base_len >= 2:
            span = max(0.0, float(ts_arr[base_len - 1] - ts_arr[0]))
            prev = meta.get("baseline_duration_s")
            meta["baseline_duration_s"] = span if prev is None else max(prev, span)
        if exceedance is not None:
            merge_exceedance(exceedance, svc_id, v_arr, base_len)
        prev_c, prev_e = out.get(svc_id, (0.0, 0.0))
        out[svc_id] = (max(prev_c, c_max), max(prev_e, e_max))
    return out


def parse_otlp_resource_spans(
    spans_path: Path, *, alert_time: float | None = None, system_id: str = "otel"
) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """Parse OTLP/JSON ``resourceSpans`` into per-service p95 log-ratios & observed call edges."""
    doc = json.loads(spans_path.read_text(encoding="utf-8"))
    recs: list[dict[str, Any]] = []
    span_to_svc: dict[str, str] = {}
    for rs in doc.get("resourceSpans") or []:
        r_attrs = (rs.get("resource") or {}).get("attributes") or []
        svc = _otlp_attr(r_attrs, "service.name") or "unknown"
        svc_id = f"{system_id}:{svc}" if ":" not in svc else svc
        for ss in rs.get("scopeSpans") or []:
            for sp in ss.get("spans") or []:
                s_ns = float(sp.get("startTimeUnixNano", 0))
                e_ns = float(sp.get("endTimeUnixNano", s_ns))
                dur_ms = max(0.001, (e_ns - s_ns) / 1e6)
                sid = str(sp.get("spanId", ""))
                pid = str(sp.get("parentSpanId", ""))
                if sid:
                    span_to_svc[sid] = svc_id
                recs.append(
                    {
                        "time_s": s_ns / 1e9,
                        "service_id": svc_id,
                        "parent_span_id": pid,
                        "dur": dur_ms,
                    }
                )
    if not recs:
        return {}, []
    split_t = (
        alert_time if alert_time is not None else sorted(r["time_s"] for r in recs)[len(recs) // 2]
    )
    norm_d: dict[str, list[float]] = {}
    fault_d: dict[str, list[float]] = {}
    edges_c: dict[tuple[str, str], list[int]] = {}
    for r in recs:
        (norm_d if r["time_s"] < split_t else fault_d).setdefault(r["service_id"], []).append(
            r["dur"]
        )
        ps = span_to_svc.get(r["parent_span_id"])
        if ps and ps != r["service_id"]:
            edges_c.setdefault((ps, r["service_id"]), [0, 0])[
                0 if r["time_s"] < split_t else 1
            ] += 1
    scores = {
        s: max(
            0.0,
            math.log(
                max(float(np.percentile(fl, 95)), 1e-3)
                / max(
                    float(np.percentile(norm_d[s], 95))
                    if s in norm_d
                    else float(np.percentile(fl, 95)),
                    1e-3,
                )
            ),
        )
        for s, fl in fault_d.items()
    }
    edges = [
        {
            "caller_service_id": u,
            "callee_service_id": v,
            "edge_semantics": "observed_call",
            "normal_call_count": c[0],
            "faulty_call_count": c[1],
            "source_ref": f"{spans_path.name}#{u}->{v}",
        }
        for (u, v), c in sorted(edges_c.items())
        if c[1] > 0
    ]
    return scores, edges


def parse_otlp_resource_logs(
    logs_path: Path, *, alert_time: float | None = None, system_id: str = "otel"
) -> tuple[dict[str, float], int]:
    """Parse OTLP/JSON ``resourceLogs`` into per-service error-rate deltas + injection hits."""
    doc = json.loads(logs_path.read_text(encoding="utf-8"))
    recs: list[tuple[float, str, bool]] = []
    inj = 0
    for rl in doc.get("resourceLogs") or []:
        r_attrs = (rl.get("resource") or {}).get("attributes") or []
        svc = _otlp_attr(r_attrs, "service.name") or "unknown"
        svc_id = f"{system_id}:{svc}" if ":" not in svc else svc
        for sl in rl.get("scopeLogs") or []:
            for lr in sl.get("logRecords") or []:
                t_s = float(lr.get("timeUnixNano", 0)) / 1e9
                sev = str(lr.get("severityText", "")).lower()
                body = str((lr.get("body") or {}).get("stringValue", ""))
                inj += len(detect_prompt_injection_signals(body))
                is_err = sev in ("error", "fatal", "critical") or (
                    "error" in body.lower() or "timeout" in body.lower()
                )
                recs.append((t_s, svc_id, is_err))
    if not recs:
        return {}, inj
    split_t = alert_time if alert_time is not None else sorted(r[0] for r in recs)[len(recs) // 2]
    ne: dict[str, list[float]] = {}
    fe: dict[str, list[float]] = {}
    for t_s, svc_id, is_err in recs:
        (ne if t_s < split_t else fe).setdefault(svc_id, []).append(1.0 if is_err else 0.0)
    return (
        {
            s: max(0.0, float(np.mean(fl)) - (float(np.mean(ne[s])) if s in ne else 0.0))
            for s, fl in fe.items()
        },
        inj,
    )


def build_signal_input_from_otlp(
    *,
    incident_id: str,
    prom_path: Path | None = None,
    spans_path: Path | None = None,
    logs_path: Path | None = None,
    alert_time: float | None = None,
    system_id: str = "otel",
) -> dict[str, Any]:
    """Combine Prometheus query_range JSON + OTLP resourceSpans + resourceLogs."""
    exceedance: dict[str, tuple[int, int]] = {}
    prom_meta: dict[str, float] = {}
    sm = (
        parse_prometheus_query_range(
            prom_path,
            alert_time=alert_time,
            system_id=system_id,
            exceedance=exceedance,
            meta=prom_meta,
        )
        if prom_path and prom_path.exists()
        else {}
    )
    st, edges = (
        parse_otlp_resource_spans(spans_path, alert_time=alert_time, system_id=system_id)
        if spans_path and spans_path.exists()
        else ({}, [])
    )
    sl, inj = (
        parse_otlp_resource_logs(logs_path, alert_time=alert_time, system_id=system_id)
        if logs_path and logs_path.exists()
        else ({}, 0)
    )
    mods = [m for m, ok in (("metrics", bool(sm)), ("logs", bool(sl)), ("traces", bool(st))) if ok]
    all_s = sorted(set(sm) | set(sl) | set(st))
    cm = max((v[0] for v in sm.values()), default=1.0) or 1.0
    lm = max(sl.values(), default=1.0) or 1.0
    tm = max(st.values(), default=1.0) or 1.0
    wt = ((0.5 if sm else 0.0) + (0.25 if sl else 0.0) + (0.25 if st else 0.0)) or 1.0
    ranked = [
        {
            "service_id": s,
            "score": round(
                (
                    0.5 * (sm.get(s, (0.0, 0.0))[0] / cm)
                    + 0.25 * (sl.get(s, 0.0) / lm)
                    + 0.25 * (st.get(s, 0.0) / tm)
                )
                / wt,
                6,
            ),
            "score_is_probability": False,
            "model_id": "otlp_unsupervised_multimodal_v1",
        }
        for s in all_s
    ]
    ranked.sort(key=lambda r: (-float(str(r["score"])), str(r["service_id"])))
    return {
        "available_modalities": mods,
        "ranked_candidates": ranked,
        "incident_exceedance": max_exceedance(exceedance),
        "baseline_duration_s": prom_meta.get("baseline_duration_s"),
        "metrics": {
            "available": bool(sm),
            "top_services": [
                {
                    "service_id": s,
                    "score": round(v[0], 4),
                    "summary": f"Prometheus CUSUM={v[0]:.2f}, EWMA={v[1]:.2f}",
                    "source_ref": f"{prom_path.name}#{s}" if prom_path else "",
                }
                for s, v in sorted(sm.items(), key=lambda x: -x[1][0])[:3]
                if v[0] > 0
            ],
        },
        "logs": {
            "available": bool(sl),
            "top_services": [
                {
                    "service_id": s,
                    "score": round(v, 4),
                    "summary": f"OTLP log err_delta=+{v:.3f} (inj={inj})",
                    "source_ref": f"{logs_path.name}#{s}" if logs_path else "",
                }
                for s, v in sorted(sl.items(), key=lambda x: -x[1])[:3]
                if v > 0
            ],
        },
        "traces": {
            "available": bool(st),
            "top_services": [
                {
                    "service_id": s,
                    "score": round(v, 4),
                    "summary": f"OTLP span p95 lr=+{v:.3f}",
                    "source_ref": f"{spans_path.name}#{s}" if spans_path else "",
                }
                for s, v in sorted(st.items(), key=lambda x: -x[1])[:3]
                if v > 0
            ],
        },
        "dependency_edges": edges,
        "query_hint": f"{incident_id} " + " ".join(mods) + " latency timeout error",
    }
