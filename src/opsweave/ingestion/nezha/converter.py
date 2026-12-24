"""Convert Nezha (FSE 2023) CSV files into RCAEval-shaped tables (no label leakage)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from opsweave.common.security import ensure_within_directory, normalise_service_name

CODE_FAULTS = frozenset({"return", "exception"})
_POD_SUFFIX_RE = re.compile(r"-[a-f0-9]{8,10}-[a-z0-9]{5}$")
_CONSTRUCT_MINUTE: dict[str, tuple[str, str]] = {
    "2022-08-22": ("ob", "03_51"),
    "2022-08-23": ("ob", "17_00"),
    "2023-01-29": ("tt", "08_50"),
    "2023-01-30": ("tt", "11_39"),
}
_METRIC_MAP = (
    ("CpuUsageRate(%)", "cpu"),
    ("MemoryUsageRate(%)", "mem"),
    ("PodServerLatencyP90(s)", "latency-90"),
    ("PodServerLatencyP95(s)", "latency"),
    ("PodWorkload(Ops)", "workload"),
)


@dataclass(frozen=True)
class NezhaCaseLabel:
    case_id: str
    day: str
    system_id: str
    inject_s: int
    prev_inject_s: int | None
    root_service_id: str
    fault: str


@dataclass(frozen=True)
class NezhaConvertedCase:
    """Telemetry only; labels live solely in ``NezhaCaseLabel``."""

    system_id: str
    inject_s: int
    metrics: pd.DataFrame
    logs: pd.DataFrame
    traces: pd.DataFrame


def pod_to_service(pod_name: str) -> str:
    stripped = _POD_SUFFIX_RE.sub("", str(pod_name).strip())
    return normalise_service_name(stripped)


def parse_utc_str(ts_str: str) -> int:
    return int(
        datetime.strptime(ts_str.strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC).timestamp()
    )


def unwrap_log_message(raw: object) -> tuple[str, str]:
    """Unwrap Nezha JSON container log envelopes into ``(level, message)``."""
    text = "" if raw is None or (isinstance(raw, float) and np.isnan(raw)) else str(raw)
    inner = text
    try:
        outer = json.loads(text)
        if isinstance(outer, dict) and "log" in outer:
            inner = str(outer["log"])
    except (json.JSONDecodeError, TypeError):
        pass
    inner_strip = inner.strip()
    if inner_strip.startswith("{"):
        try:
            obj = json.loads(inner_strip)
            if isinstance(obj, dict):
                lvl = str(obj.get("severity") or obj.get("level") or "").strip()
                msg = str(obj.get("message") or inner_strip)
                return lvl, (f"{lvl} {msg}".strip() if lvl else msg)
        except (json.JSONDecodeError, TypeError):
            pass
    # Train Ticket Spring Boot lines: "16:42:22.382 INFO  ..."
    parts = inner_strip.split(None, 2)
    if len(parts) >= 2 and parts[1].upper() in (
        "INFO",
        "WARN",
        "WARNING",
        "ERROR",
        "DEBUG",
        "FATAL",
    ):
        return parts[1].lower(), inner_strip
    return "", inner_strip


def read_nezha_labels(raw_dir: Path) -> list[NezhaCaseLabel]:
    labels: list[NezhaCaseLabel] = []
    for day, (sys_id, _) in sorted(_CONSTRUCT_MINUTE.items()):
        path = ensure_within_directory(
            raw_dir, raw_dir / "rca_data" / day / f"{day}-fault_list.json"
        )
        payload = json.loads(path.read_text(encoding="utf-8"))
        entries = sorted(
            (row for rows in payload.values() if isinstance(rows, list) for row in rows),
            key=lambda r: parse_utc_str(str(r["inject_time"])),
        )
        prev_s: int | None = None
        for row in entries:
            inj_s = parse_utc_str(str(row["inject_time"]))
            svc = pod_to_service(str(row["inject_pod"]))
            slug = datetime.fromtimestamp(inj_s, tz=UTC).strftime("%H%M%S")
            labels.append(
                NezhaCaseLabel(
                    case_id=f"{day}_{slug}",
                    day=day,
                    system_id=sys_id,
                    inject_s=inj_s,
                    prev_inject_s=prev_s,
                    root_service_id=f"{sys_id}:{svc}",
                    fault=str(row["inject_type"]),
                )
            )
            prev_s = inj_s
    return labels


def _parse_metric_time(series: pd.Series) -> np.ndarray:
    cleaned = series.astype(str).str.replace(r"\s+UTC.*$", "", regex=True)
    dt = pd.to_datetime(cleaned, utc=True)
    return (
        np.asarray(dt.dt.tz_localize(None).astype("datetime64[ns]"), dtype="int64") // 1_000_000_000
    )


def load_day_metrics(day_dir: Path) -> pd.DataFrame:
    """Read one day's pod metric CSVs into a single wide table indexed by UTC Unix seconds."""
    cols_map: dict[str, pd.Series] = {}
    for path in sorted((day_dir / "metric").glob("*_metric.csv")):
        svc = pod_to_service(path.name.removesuffix("_metric.csv"))
        df = pd.read_csv(path)
        t_s = _parse_metric_time(df["Time"])
        idx = pd.Index(t_s, name="time")
        for src_col, dst_suffix in _METRIC_MAP:
            if src_col in df.columns:
                ser = pd.to_numeric(df[src_col], errors="coerce")
                ser.index = idx
                cols_map[f"{svc}_{dst_suffix}"] = ser[~ser.index.duplicated(keep="first")]
        if "PodSuccessRate(%)" in df.columns:
            succ = pd.to_numeric(df["PodSuccessRate(%)"], errors="coerce")
            err = 100.0 - succ
            err.index = idx
            cols_map[f"{svc}_error"] = err[~err.index.duplicated(keep="first")]
    wide = pd.DataFrame(dict(sorted(cols_map.items()))).sort_index()
    return wide.reset_index()


def _read_trace_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(
            columns=[
                "traceID",
                "spanID",
                "parentSpanID",
                "serviceName",
                "startTime",
                "duration",
                "statusCode",
            ]
        )
    raw = pd.read_csv(
        path,
        usecols=["TraceID", "SpanID", "ParentID", "PodName", "StartTimeUnixNano", "Duration"],
    )
    if raw.empty:
        return pd.DataFrame(
            columns=[
                "traceID",
                "spanID",
                "parentSpanID",
                "serviceName",
                "startTime",
                "duration",
                "statusCode",
            ]
        )
    parents = raw["ParentID"].fillna("").astype(str)
    parents = parents.where(parents != "root", "")
    svcs = (
        raw["PodName"]
        .astype(str)
        .map({p: pod_to_service(p) for p in raw["PodName"].astype(str).unique()})
    )
    return pd.DataFrame(
        {
            "traceID": raw["TraceID"].astype(str),
            "spanID": raw["SpanID"].astype(str),
            "parentSpanID": parents,
            "serviceName": svcs,
            "startTime": pd.to_numeric(raw["StartTimeUnixNano"], errors="coerce")
            .fillna(0)
            .astype("int64")
            // 1_000,
            "duration": pd.to_numeric(raw["Duration"], errors="coerce")
            .fillna(0.0)
            .astype("float64"),
            "statusCode": pd.Series(pd.NA, index=raw.index, dtype="Int64"),
        }
    )


def _read_log_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=["timestamp", "container_name", "level", "message"])
    raw = pd.read_csv(path, usecols=["TimeUnixNano", "PodName", "Log"])
    if raw.empty:
        return pd.DataFrame(columns=["timestamp", "container_name", "level", "message"])
    svcs = (
        raw["PodName"]
        .astype(str)
        .map({p: pod_to_service(p) for p in raw["PodName"].astype(str).unique()})
    )
    unwrapped = [unwrap_log_message(x) for x in raw["Log"].tolist()]
    return pd.DataFrame(
        {
            "timestamp": pd.to_numeric(raw["TimeUnixNano"], errors="coerce")
            .fillna(0)
            .astype("int64")
            // 1_000_000_000,
            "container_name": svcs,
            "level": [u[0] for u in unwrapped],
            "message": [u[1] for u in unwrapped],
        }
    )


def load_construct_baseline(raw_dir: Path, day: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    _, hhmm = _CONSTRUCT_MINUTE[day]
    base = ensure_within_directory(raw_dir, raw_dir / "construct_data" / day)
    traces = _read_trace_csv(base / "trace" / f"{hhmm}_trace.csv")
    logs = _read_log_csv(base / "log" / f"{hhmm}_log.csv")
    return traces, logs


def convert_nezha_case(
    raw_dir: Path,
    *,
    day: str,
    system_id: str,
    inject_s: int,
    prev_inject_s: int | None,
    day_metrics: pd.DataFrame,
    base_traces: pd.DataFrame,
    base_logs: pd.DataFrame,
) -> NezhaConvertedCase:
    """Build one leak-free Nezha case using only timestamps and telemetry."""
    # Metrics baseline: [inject_s - 300, inject_s), avoiding previous fault tail where possible.
    win_start = inject_s - 300
    if prev_inject_s is not None and prev_inject_s + 180 > win_start:
        cand_start = prev_inject_s + 180
        cand_rows = day_metrics[
            (day_metrics["time"] >= cand_start) & (day_metrics["time"] < inject_s)
        ]
        win_start = cand_start if len(cand_rows) >= 2 else inject_s - 180
    metrics = day_metrics[
        (day_metrics["time"] >= win_start) & (day_metrics["time"] <= inject_s + 180)
    ].reset_index(drop=True)

    # Traces & logs: construct_data 1-min baseline shifted strictly before inject_s.
    t_norm = base_traces.copy()
    if not t_norm.empty:
        t0_s = int(t_norm["startTime"].min() // 1_000_000)
        shift_us = ((inject_s - 60) - t0_s) * 1_000_000
        t_norm["startTime"] = t_norm["startTime"] + shift_us
    l_norm = base_logs.copy()
    if not l_norm.empty:
        l0_s = int(l_norm["timestamp"].min())
        shift_s = (inject_s - 60) - l0_s
        l_norm["timestamp"] = l_norm["timestamp"] + shift_s

    day_dir = ensure_within_directory(raw_dir, raw_dir / "rca_data" / day)
    dt0 = datetime.fromtimestamp(inject_s, tz=UTC)
    f_traces_parts: list[pd.DataFrame] = []
    f_logs_parts: list[pd.DataFrame] = []
    for k in (0, 1, 2):
        hhmm = (dt0 + timedelta(minutes=k)).strftime("%H_%M")
        ft = _read_trace_csv(day_dir / "trace" / f"{hhmm}_trace.csv")
        if not ft.empty:
            f_traces_parts.append(ft[ft["startTime"] >= inject_s * 1_000_000])
        fl = _read_log_csv(day_dir / "log" / f"{hhmm}_log.csv")
        if not fl.empty:
            f_logs_parts.append(fl[fl["timestamp"] >= inject_s])

    traces = pd.concat([t_norm, *f_traces_parts], ignore_index=True)
    logs = pd.concat([l_norm, *f_logs_parts], ignore_index=True)
    return NezhaConvertedCase(
        system_id=system_id,
        inject_s=inject_s,
        metrics=metrics,
        logs=logs,
        traces=traces,
    )
