"""A tiny synthetic OpenRCA 2.0 case: shapes, units, window edges and label separation."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from opsweave.config.settings import DetectorParams
from opsweave.ingestion.openrca2.converter import convert_case, read_single_root_labels
from opsweave.ingestion.openrca2.features import extract_features

START, INJECT, END = 1_777_000_000, 1_777_000_300, 1_777_000_600


def _at(seconds: float) -> pd.Timestamp:
    return pd.Timestamp(int(seconds * 1e9), unit="ns", tz="UTC")


def _write_case(raw: Path) -> None:
    case = raw / "cases" / "c1"
    case.mkdir(parents=True)
    env = {"NAMESPACE": "hs1", "NORMAL_START": str(START), "ABNORMAL_START": str(INJECT)}
    (case / "env.json").write_text(json.dumps(env | {"ABNORMAL_END": str(END)}), encoding="utf-8")
    for phase, lo, hi in (("normal", START, INJECT), ("abnormal", INJECT, END)):
        broken = phase == "abnormal"
        spans, logs, gauges = [], [], []
        for i, t in enumerate(range(lo, hi)):
            for service, parent, kind in (
                ("loadgenerator", "", "Client"),
                ("Front End", "loadgenerator", "Server"),
                ("geo", "Front End", "Server"),
            ):
                slow = broken and service != "loadgenerator"
                spans.append(
                    {
                        "time": _at(t + 0.5),
                        "trace_id": f"{phase}{i}",
                        "span_id": service,
                        "parent_span_id": parent or None,
                        "attr.span_kind": kind,
                        "service_name": service,
                        "duration": 500_000_000 if slow else 2_000_000 + 1_000 * (i % 7),
                        "attr.status_code": "Error" if broken and service == "geo" else "Unset",
                    }
                )
            logs.append(
                {
                    "time": _at(t + 0.2),
                    "level": "ERROR" if broken else "INFO",
                    "service_name": "geo",
                    "message": "lookup",
                }
            )
            if t % 10 == 0:
                for service in ("geo", "Front End", "hs1", "", "mongodb-geo"):
                    for metric, value in (
                        ("container.cpu.usage", 0.02),
                        ("container.memory.working_set", 1e6 + i),
                        ("k8s.pod.phase", 2.0),
                    ):
                        gauges.append(
                            {
                                "time": _at(t),
                                "metric": metric,
                                "value": value,
                                "service_name": service,
                            }
                        )
        pd.DataFrame(spans).to_parquet(case / f"{phase}_traces.parquet")
        pd.DataFrame(logs).to_parquet(case / f"{phase}_logs.parquet")
        pd.DataFrame(gauges).to_parquet(case / f"{phase}_metrics.parquet")
    rows = [
        {"name": "c1", "system": "hs", "root_services": ["geo"], "n_required_faults": 1}
        | {"chaos_types": ["JVMException"]},
        {"name": "c2", "system": "ts", "root_services": ["a", "b"], "n_required_faults": 2}
        | {"chaos_types": ["PodFailure"]},
    ]
    lines = "\n".join(json.dumps(r) for r in rows)
    (raw / "manifest.jsonl").write_text(lines + "\n", encoding="utf-8")


@pytest.fixture
def raw(tmp_path: Path) -> Path:
    _write_case(tmp_path)
    return tmp_path


def test_labels_keep_only_cases_with_one_root(raw: Path) -> None:
    (label,) = read_single_root_labels(raw)
    assert (label.case, label.root_service_id, label.is_code_fault) == ("c1", "hs:geo", True)


def test_units_window_edges_and_excluded_services(raw: Path) -> None:
    case = convert_case(raw, "c1", "hs")
    wide = case.metrics.set_index("time")
    assert (wide.index[0], wide.index[-1], case.inject_s) == (START, END - 1, INJECT)
    services = {c.split("_", 1)[0] for c in wide.columns}
    assert services == {"geo", "front-end", "mongodb-geo"}
    assert set(case.traces["serviceName"]) == {"geo", "front-end"}

    assert wide["geo_cpu"].dropna().unique().tolist() == pytest.approx([2.0])
    assert wide["geo_workload"].unique().tolist() == [1.0]
    # The first faulty second must not mix with the last healthy one, on either side.
    assert wide.loc[INJECT - 1, "geo_latency-90"] < 0.01
    assert wide.loc[INJECT, "geo_latency-90"] == pytest.approx(0.5)
    assert wide.loc[: INJECT - 1, "geo_error"].max() == 0
    assert wide.loc[INJECT:, "geo_error"].min() == 1.0
    assert "front-end_error" not in wide.columns
    assert case.logs["message"].iloc[-1] == "ERROR lookup"


def test_telemetry_does_not_depend_on_the_label_files(raw: Path) -> None:
    before = convert_case(raw, "c1", "hs").metrics
    for name in ("label.json", "injection.json", "causal_graph.json"):
        (raw / "cases" / "c1" / name).write_text("not even json", encoding="utf-8")
    pd.testing.assert_frame_equal(before, convert_case(raw, "c1", "hs").metrics)


def test_healthy_half_contains_no_faulty_data(raw: Path) -> None:
    healthy = convert_case(raw, "c1", "hs").healthy_half()
    assert healthy.inject_s == START + 150
    assert healthy.metrics["time"].max() < INJECT
    assert healthy.logs["message"].unique().tolist() == ["INFO lookup"]
    assert healthy.traces["startTime"].max() < INJECT * 1_000_000


def test_features_match_the_training_schema(raw: Path) -> None:
    case = convert_case(raw, "c1", "hs")
    features = extract_features(case, "ORCA2-HS:c1", DetectorParams())
    row = features.set_index("candidate_service_id").loc["hs:geo"]
    assert row["trace_error_rate_delta"] == pytest.approx(1.0)
    assert row["log_err_rate_delta"] == pytest.approx(1.0)
    assert row["topo_in_degree"] == 1.0
    numbers = features.drop(columns=["incident_id", "candidate_service_id"]).to_numpy("float64")
    assert np.isfinite(numbers).all()
