"""Turn one OpenRCA 2.0 case into the RCAEval-shaped tables the ranker was trained on."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from opsweave.common.security import ensure_within_directory, normalise_service_name

SYSTEM_IDS = {"ts": "tt", "hs": "hs", "otel-demo": "otel"}
CODE_FAULTS = frozenset({"JVMLatency", "JVMException", "JVMReturn"})
# These drive or observe the system under test; they are not part of it.
NOT_CANDIDATES = frozenset({"loadgenerator", "load-generator", "otel-collector"})
HOLD_SECONDS = 30
BIN_SECONDS = 10
_SERVER_KINDS = ("Server", "Consumer")
_RESOURCE_METRICS = {
    "container.cpu.usage": ("cpu", 100.0),
    "container.memory.working_set": ("mem", 1.0),
}


@dataclass(frozen=True)
class ConvertedCase:
    """Telemetry only. The label lives in ``CaseLabel`` so that it cannot leak in here."""

    system_id: str
    start_s: int
    inject_s: int
    metrics: pd.DataFrame
    logs: pd.DataFrame
    traces: pd.DataFrame

    def healthy_half(self) -> ConvertedCase:
        """Return only the time before the fault, with its middle as the pretended fault time."""
        limit_us = self.inject_s * 1_000_000
        return ConvertedCase(
            system_id=self.system_id,
            start_s=self.start_s,
            inject_s=self.start_s + (self.inject_s - self.start_s) // 2,
            metrics=self.metrics[self.metrics["time"] < self.inject_s].reset_index(drop=True),
            logs=self.logs[self.logs["timestamp"] < self.inject_s].reset_index(drop=True),
            traces=self.traces[self.traces["startTime"] < limit_us].reset_index(drop=True),
        )


@dataclass(frozen=True)
class CaseLabel:
    case: str
    system_id: str
    root_service_id: str
    fault: str

    @property
    def is_code_fault(self) -> bool:
        return self.fault in CODE_FAULTS


def read_single_root_labels(raw_dir: Path) -> list[CaseLabel]:
    """Labels of all cases in which exactly one service is the required root cause."""
    labels: list[CaseLabel] = []
    lines = (raw_dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    for row in (json.loads(line) for line in lines if line.strip()):
        if len(row["root_services"]) != 1 or row["n_required_faults"] != 1:
            continue
        system_id = SYSTEM_IDS[row["system"]]
        labels.append(
            CaseLabel(
                case=str(row["name"]),
                system_id=system_id,
                root_service_id=f"{system_id}:{normalise_service_name(row['root_services'][0])}",
                fault=str(row["chaos_types"][0]),
            )
        )
    return sorted(labels, key=lambda label: label.case)


def _epoch_ns(times: pd.Series) -> np.ndarray:
    return np.asarray(
        pd.to_datetime(times, utc=True).dt.tz_localize(None).astype("datetime64[ns]"), dtype="int64"
    )


def _read_both(case_dir: Path, name: str, columns: list[str]) -> pd.DataFrame:
    frames = [
        pd.read_parquet(case_dir / f"{phase}_{name}.parquet", columns=columns)
        for phase in ("normal", "abnormal")
    ]
    return pd.concat([f for f in frames if not f.empty] or frames[:1], ignore_index=True)


def _keep_services(df: pd.DataFrame, namespace: str) -> pd.DataFrame:
    names = df["service_name"].fillna("").astype(str).str.strip()
    drop = NOT_CANDIDATES | {"", namespace}
    keep = ~names.str.lower().isin(drop)
    out = df[keep].copy()
    out["service_name"] = names[keep].map(
        {n: normalise_service_name(n) for n in names[keep].unique()}
    )
    return out


def _resource_columns(metrics: pd.DataFrame, grid: np.ndarray) -> dict[str, np.ndarray]:
    columns: dict[str, np.ndarray] = {}
    wanted = metrics[metrics["metric"].isin(list(_RESOURCE_METRICS))]
    seconds = _epoch_ns(wanted["time"]) // 1_000_000_000
    values = (
        wanted["value"]
        .astype("float64")
        .groupby([wanted["service_name"], wanted["metric"], seconds])
    )
    for (service, metric), series in values.mean().groupby(level=[0, 1]):
        name, factor = _RESOURCE_METRICS[str(metric)]
        held = series.droplevel([0, 1]).reindex(grid).ffill(limit=HOLD_SECONDS)
        if held.notna().any():
            columns[f"{service}_{name}"] = held.to_numpy(dtype="float64") * factor
    return columns


def _request_columns(spans: pd.DataFrame, grid: np.ndarray, inject_s: int) -> dict[str, np.ndarray]:
    """Rate, errors and latency per service from server spans, in bins aligned to the fault."""
    columns: dict[str, np.ndarray] = {}
    served = spans[spans["kind"].isin(_SERVER_KINDS)]
    grid_bins = (grid - inject_s) // BIN_SECONDS
    all_bins = np.unique(grid_bins)
    bins = (served["startTime"].to_numpy(dtype="int64") // 1_000_000 - inject_s) // BIN_SECONDS
    for service, group in served.assign(bin=bins).groupby("serviceName"):
        by_bin = group.groupby("bin")
        seconds = group["duration"] / 1e6
        latency = seconds.groupby(group["bin"])
        failed = (group["statusCode"].fillna(0) != 0).groupby(group["bin"]).sum()
        table = {
            "workload": by_bin.size().reindex(all_bins, fill_value=0) / BIN_SECONDS,
            "latency-50": latency.quantile(0.5).reindex(all_bins),
            "latency-90": latency.quantile(0.9).reindex(all_bins),
        }
        if failed.sum() > 0:
            table["error"] = failed.reindex(all_bins, fill_value=0) / BIN_SECONDS
        for name, series in table.items():
            columns[f"{service}_{name}"] = series.reindex(grid_bins).to_numpy(dtype="float64")
    return columns


def convert_case(raw_dir: Path, case: str, system_id: str) -> ConvertedCase:
    """Read one case. Uses its telemetry and window times, never its label files."""
    case_dir = ensure_within_directory(raw_dir, raw_dir / "cases" / case)
    env = json.loads((case_dir / "env.json").read_text(encoding="utf-8"))
    start_s, inject_s, end_s = (
        int(env[key]) for key in ("NORMAL_START", "ABNORMAL_START", "ABNORMAL_END")
    )
    namespace = str(env.get("NAMESPACE", "")).lower()

    raw_spans = _keep_services(
        _read_both(
            case_dir,
            "traces",
            [
                "time",
                "trace_id",
                "span_id",
                "parent_span_id",
                "attr.span_kind",
                "service_name",
                "duration",
                "attr.status_code",
            ],
        ),
        namespace,
    )
    status = raw_spans["attr.status_code"].map({"Error": 2, "Ok": 0}).astype("Int64")
    spans = pd.DataFrame(
        {
            "traceID": raw_spans["trace_id"].astype(str),
            "spanID": raw_spans["span_id"].astype(str),
            "parentSpanID": raw_spans["parent_span_id"].fillna("").astype(str),
            "serviceName": raw_spans["service_name"],
            "startTime": _epoch_ns(raw_spans["time"]) // 1_000,
            "duration": raw_spans["duration"].astype("float64") / 1_000.0,
            "statusCode": status,
            "kind": raw_spans["attr.span_kind"],
        }
    )
    in_window = spans["startTime"].between(start_s * 1_000_000, end_s * 1_000_000 - 1)
    spans = spans[in_window].reset_index(drop=True)

    raw_logs = _keep_services(
        _read_both(case_dir, "logs", ["time", "level", "service_name", "message"]), namespace
    )
    logs = pd.DataFrame(
        {
            "timestamp": _epoch_ns(raw_logs["time"]) // 1_000_000_000,
            "container_name": raw_logs["service_name"],
            "level": raw_logs["level"].fillna("").astype(str),
            "message": raw_logs["level"].fillna("").astype(str)
            + " "
            + raw_logs["message"].fillna("").astype(str),
        }
    )
    logs = logs[logs["timestamp"].between(start_s, end_s - 1)].reset_index(drop=True)

    gauges = _keep_services(
        _read_both(case_dir, "metrics", ["time", "metric", "value", "service_name"]), namespace
    )
    grid = np.arange(start_s, end_s, dtype="int64")
    columns = _resource_columns(gauges, grid) | _request_columns(spans, grid, inject_s)
    metrics = pd.DataFrame({"time": grid, **dict(sorted(columns.items()))})
    return ConvertedCase(
        system_id=system_id,
        start_s=start_s,
        inject_s=inject_s,
        metrics=metrics,
        logs=logs,
        traces=spans.drop(columns="kind"),
    )
