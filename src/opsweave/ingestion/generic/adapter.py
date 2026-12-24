"""Bring-your-own telemetry adapter (CSV/Parquet metrics, JSONL/CSV logs, CSV/JSON spans).

Allows any SRE team to run OpsWeave investigations on their own exported Prometheus, Loki,
Tempo, or Jaeger snapshots without downloading RCAEval datasets.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from opsweave.common.redaction import detect_prompt_injection_signals, redact_sensitive_text
from opsweave.metrics.detectors import exceedance_counts


def _read_table(path: Path) -> pd.DataFrame:
    suf = path.suffix.lower()
    if suf == ".parquet":
        return pd.read_parquet(path)
    if suf == ".csv":
        return pd.read_csv(path)
    if suf in (".jsonl", ".ndjson"):
        rows = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        return pd.DataFrame(rows)
    if suf == ".json":
        obj = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(obj, list):
            return pd.DataFrame(obj)
        if isinstance(obj, dict) and isinstance(obj.get("data"), list):
            return pd.DataFrame(obj["data"])
        msg = f"Unsupported JSON structure in {path}; expected list or {{'data': [...]}}"
        raise ValueError(msg)
    msg = f"Unsupported telemetry file suffix: {suf}"
    raise ValueError(msg)


def _split_service_metric(col: str) -> tuple[str, str]:
    if ":" in col:
        s, m = col.split(":", 1)
        return s.strip(), m.strip()
    if "_" in col:
        s, m = col.split("_", 1)
        return s.strip(), m.strip()
    return col.strip(), "value"


def _read_metrics(path: Path) -> tuple[pd.DataFrame, str | None]:
    """Read metrics as one row per time and one ``<service>_<metric>`` column per series.

    Tables with a service column (one row per time and service) are turned into that shape.
    Returns the table and the name of its time column, if it has one.
    """
    table = _read_table(path)
    time_col = next((c for c in ("time", "timestamp", "ts") if c in table.columns), None)
    names = [c for c in table.columns if c != time_col]
    service_col = next((c for c in ("service", "service_name") if c in names), None)
    if service_col is not None:
        names.remove(service_col)
    values = table[names].apply(pd.to_numeric, errors="coerce").dropna(axis=1, how="all")
    if time_col is None:
        if values.empty or service_col is not None:
            msg = (
                "the metrics are not a table OpsWeave can read; expected a time column and one "
                "column per metric, named <service>_<metric>, or a service column beside them"
            )
            raise ValueError(msg)
        return values, None
    if service_col is not None and not values.empty:
        by_service = values.groupby([table[time_col], table[service_col]]).mean().unstack()
        by_service.columns = [f"{service}:{metric}" for metric, service in by_service.columns]
        return by_service.dropna(axis=1, how="all").reset_index(), time_col
    return values.assign(**{time_col: table[time_col]}), time_col


def _split_windows(vals: np.ndarray, baseline_len: int) -> tuple[np.ndarray, np.ndarray]:
    """Split into finite baseline and post-alert samples. A gap stays a gap, never a zero."""
    b_end = max(2, min(baseline_len, len(vals) - 2))
    base, post = vals[:b_end], vals[b_end:]
    return base[np.isfinite(base)], post[np.isfinite(post)]


def merge_exceedance(
    counts: dict[str, tuple[int, int]], service_id: str, vals: np.ndarray, baseline_len: int
) -> None:
    """Accumulate post-alert exceedance counts for ``service_id`` across its metrics."""
    base, post = _split_windows(vals, baseline_len)
    hit, n = exceedance_counts(base, post) if len(base) >= 2 else (0, 0)
    prev_hit, prev_n = counts.get(service_id, (0, 0))
    counts[service_id] = (prev_hit + hit, prev_n + n)


def max_exceedance(counts: dict[str, tuple[int, int]]) -> float | None:
    rates = [hit / n for hit, n in counts.values() if n]
    return max(rates) if rates else None


def _service_cusum(vals: np.ndarray, baseline_len: int) -> tuple[float, float]:
    base, post = _split_windows(vals, baseline_len)
    if len(base) < 2 or len(post) < 2:
        return 0.0, 0.0
    med = float(np.median(base))
    mad = float(np.median(np.abs(base - med)))
    scale = max(1.4826 * mad, float(np.std(base)), 1e-6)
    z = (post - med) / scale
    pos_c = 0.0
    neg_c = 0.0
    max_c = 0.0
    for zi in z:
        pos_c = max(0.0, pos_c + float(zi) - 0.5)
        neg_c = max(0.0, neg_c - float(zi) - 0.5)
        max_c = max(max_c, pos_c, neg_c)
    # EWMA peak absolute z-score
    ewma = 0.0
    max_e = 0.0
    for zi in z:
        ewma = 0.25 * float(zi) + 0.75 * ewma
        max_e = max(max_e, abs(ewma))
    return max_c, max_e


def build_signal_input_from_files(
    *,
    incident_id: str,
    metrics_path: Path,
    logs_path: Path | None = None,
    traces_path: Path | None = None,
    alert_time: float | None = None,
    system_id: str = "custom",
) -> dict[str, Any]:
    """Convert exported metrics/logs/traces files into OpsWeave workflow signal input."""
    mdf, time_col = _read_metrics(metrics_path)
    baseline_duration_s: float | None = None
    if time_col is not None:
        times = pd.to_numeric(mdf[time_col], errors="coerce").to_numpy(dtype="float64")
        mdf = mdf.assign(_t=times).sort_values("_t").reset_index(drop=True)
        sorted_t = mdf["_t"].to_numpy(dtype="float64")
        if alert_time is not None:
            baseline_len = int(np.sum(sorted_t < alert_time))
        else:
            baseline_len = max(2, len(mdf) // 2)
        base_t = sorted_t[:baseline_len]
        base_t = base_t[np.isfinite(base_t)]
        if len(base_t) >= 2:
            span = float(base_t[-1] - base_t[0])
            mag = abs(float(base_t[-1]))
            scale = 1e-9 if mag > 1e17 else (1e-6 if mag > 1e14 else (1e-3 if mag > 1e11 else 1.0))
            baseline_duration_s = max(0.0, span * scale)
    else:
        baseline_len = max(2, len(mdf) // 2)

    metric_cols = [c for c in mdf.columns if c not in (time_col, "_t")]
    svc_metrics: dict[str, tuple[float, float]] = {}
    exceedance: dict[str, tuple[int, int]] = {}
    for col in metric_cols:
        svc, _mname = _split_service_metric(str(col))
        svc_id = f"{system_id}:{svc}" if ":" not in svc else svc
        vals = pd.to_numeric(mdf[col], errors="coerce").to_numpy(dtype="float64")
        c_max, e_max = _service_cusum(vals, baseline_len)
        merge_exceedance(exceedance, svc_id, vals, baseline_len)
        prev_c, prev_e = svc_metrics.get(svc_id, (0.0, 0.0))
        svc_metrics[svc_id] = (max(prev_c, c_max), max(prev_e, e_max))

    mods = ["metrics"] if svc_metrics else []
    svc_logs: dict[str, float] = {}
    log_inj_hits = 0
    if logs_path is not None and logs_path.exists():
        ldf = _read_table(logs_path)
        if not ldf.empty and "service" in ldf.columns:
            mods.append("logs")
            msg_col = "message" if "message" in ldf.columns else ldf.columns[-1]
            sev_col = "level" if "level" in ldf.columns else None
            t_col = next((c for c in ("time", "timestamp", "ts") if c in ldf.columns), None)
            if t_col is not None and alert_time is not None:
                lt = pd.to_numeric(ldf[t_col], errors="coerce")
                fault_logs = ldf[lt >= alert_time]
                norm_logs = ldf[lt < alert_time]
            else:
                split = max(1, len(ldf) // 2)
                norm_logs, fault_logs = ldf.iloc[:split], ldf.iloc[split:]
            for txt in ldf[msg_col].fillna("").astype(str):
                log_inj_hits += len(detect_prompt_injection_signals(txt))
            for svc, g in fault_logs.groupby("service"):
                svc_id = f"{system_id}:{svc}" if ":" not in str(svc) else str(svc)
                ng = norm_logs[norm_logs["service"] == svc]

                def _err_rate(frame: pd.DataFrame) -> float:
                    if frame.empty:
                        return 0.0
                    if sev_col:
                        lv = frame[sev_col].fillna("").astype(str).str.lower()
                        return float(lv.isin(["error", "fatal", "critical", "err"]).mean())
                    msgs = frame[msg_col].fillna("").astype(str).str.lower()
                    return float(
                        msgs.str.contains("error|timeout|exception|fail", regex=True).mean()
                    )

                svc_logs[svc_id] = max(0.0, _err_rate(g) - _err_rate(ng))

    svc_traces: dict[str, float] = {}
    edges_out: list[dict[str, Any]] = []
    if traces_path is not None and traces_path.exists():
        tdf = _read_table(traces_path)
        if not tdf.empty and "service" in tdf.columns and "duration_ms" in tdf.columns:
            mods.append("traces")
            t_col = next((c for c in ("time", "timestamp", "ts") if c in tdf.columns), None)
            if t_col is not None and alert_time is not None:
                tt = pd.to_numeric(tdf[t_col], errors="coerce")
                norm_sp = tdf[tt < alert_time]
                fault_sp = tdf[tt >= alert_time]
            else:
                split = max(1, len(tdf) // 2)
                norm_sp, fault_sp = tdf.iloc[:split], tdf.iloc[split:]
            for svc, g in fault_sp.groupby("service"):
                svc_id = f"{system_id}:{svc}" if ":" not in str(svc) else str(svc)
                ng = norm_sp[norm_sp["service"] == svc]
                p95_f = float(
                    np.nanpercentile(pd.to_numeric(g["duration_ms"], errors="coerce"), 95)
                )
                p95_n = (
                    float(np.nanpercentile(pd.to_numeric(ng["duration_ms"], errors="coerce"), 95))
                    if not ng.empty
                    else max(p95_f, 1.0)
                )
                lr = math.log(max(p95_f, 1e-3) / max(p95_n, 1e-3))
                svc_traces[svc_id] = max(0.0, lr)
            if "caller" in tdf.columns and "callee" in tdf.columns:
                for (u, v), eg in fault_sp.groupby(["caller", "callee"]):
                    uid = f"{system_id}:{u}" if ":" not in str(u) else str(u)
                    vid = f"{system_id}:{v}" if ":" not in str(v) else str(v)
                    if uid != vid:
                        edges_out.append(
                            {
                                "caller_service_id": uid,
                                "callee_service_id": vid,
                                "edge_semantics": "observed_call",
                                "normal_call_count": len(
                                    norm_sp[(norm_sp["caller"] == u) & (norm_sp["callee"] == v)]
                                ),
                                "faulty_call_count": len(eg),
                                "source_ref": f"{traces_path.name}#{u}->{v}",
                            }
                        )

    all_svcs = sorted(set(svc_metrics) | set(svc_logs) | set(svc_traces))
    c_max_all = max((v[0] for v in svc_metrics.values()), default=1.0) or 1.0
    l_max_all = max(svc_logs.values(), default=1.0) or 1.0
    t_max_all = max(svc_traces.values(), default=1.0) or 1.0
    ranked = []
    for svc in all_svcs:
        mc = svc_metrics.get(svc, (0.0, 0.0))[0] / c_max_all
        lc = svc_logs.get(svc, 0.0) / l_max_all if svc_logs else 0.0
        tc = svc_traces.get(svc, 0.0) / t_max_all if svc_traces else 0.0
        w_sum = 0.50 + (0.25 if "logs" in mods else 0.0) + (0.25 if "traces" in mods else 0.0)
        score = (0.50 * mc + 0.25 * lc + 0.25 * tc) / max(w_sum, 1e-6)
        ranked.append(
            {
                "service_id": svc,
                "score": round(float(score), 6),
                "score_is_probability": False,
                "model_id": "generic_unsupervised_multimodal_v1",
            }
        )
    ranked.sort(key=lambda r: (-float(str(r["score"])), str(r["service_id"])))

    m_top = [
        {
            "service_id": s,
            "score": round(v[0], 4),
            "summary": redact_sensitive_text(
                f"CUSUM max={v[0]:.2f}, EWMA={v[1]:.2f} (from {metrics_path.name})"
            )[0],
            "source_ref": f"{metrics_path.name}#{s}",
        }
        for s, v in sorted(svc_metrics.items(), key=lambda x: -x[1][0])[:3]
        if v[0] > 0
    ]
    l_top = [
        {
            "service_id": s,
            "score": round(v, 4),
            "summary": f"Error-rate delta=+{v:.3f} (prompt_injection_hits={log_inj_hits})",
            "source_ref": f"{logs_path.name}#{s}" if logs_path else "",
        }
        for s, v in sorted(svc_logs.items(), key=lambda x: -x[1])[:3]
        if v > 0
    ]
    t_top = [
        {
            "service_id": s,
            "score": round(v, 4),
            "summary": f"Span p95 latency log-ratio=+{v:.3f}",
            "source_ref": f"{traces_path.name}#{s}" if traces_path else "",
        }
        for s, v in sorted(svc_traces.items(), key=lambda x: -x[1])[:3]
        if v > 0
    ]
    return {
        "available_modalities": mods,
        "ranked_candidates": ranked,
        "incident_exceedance": max_exceedance(exceedance),
        "baseline_duration_s": baseline_duration_s,
        "metrics": {"available": "metrics" in mods, "top_services": m_top},
        "logs": {"available": "logs" in mods, "top_services": l_top},
        "traces": {"available": "traces" in mods, "top_services": t_top},
        "dependency_edges": edges_out,
        "query_hint": f"{incident_id} " + " ".join(mods) + " latency cpu error",
    }
