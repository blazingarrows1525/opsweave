"""Build ranker inputs for OpenRCA 2.0: the fault, and a healthy half-window, for every case.

Each case is cached, so the script can be stopped and started again.
"""

from __future__ import annotations

import argparse
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from opsweave.config.settings import DetectorParams
from opsweave.ingestion.generic.adapter import build_signal_input_from_files
from opsweave.ingestion.openrca2.converter import (
    CaseLabel,
    ConvertedCase,
    convert_case,
    read_single_root_labels,
)
from opsweave.ingestion.openrca2.features import extract_features

RAW = Path("data/raw/openrca2_lite")
OUT = Path("experiments/evaluation/openrca2_external_v1")
SUITES = {"tt": "ORCA2-TT", "hs": "ORCA2-HS", "otel": "ORCA2-OTEL"}


def _upload_scores(case: ConvertedCase, incident_id: str) -> pd.DataFrame:
    """Scores the product gives this telemetry when a user uploads it as files."""
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        case.metrics.to_parquet(base / "metrics.parquet")
        case.logs.rename(columns={"container_name": "service"})[
            ["timestamp", "service", "level", "message"]
        ].to_parquet(base / "logs.parquet")
        spans = case.traces
        pd.DataFrame(
            {
                "time": spans["startTime"] / 1e6,
                "service": spans["serviceName"],
                "duration_ms": spans["duration"] / 1e3,
            }
        ).to_parquet(base / "traces.parquet")
        signal = build_signal_input_from_files(
            incident_id=incident_id,
            metrics_path=base / "metrics.parquet",
            logs_path=base / "logs.parquet",
            traces_path=base / "traces.parquet",
            alert_time=float(case.inject_s),
            system_id=case.system_id,
        )
    ranked = pd.DataFrame(signal["ranked_candidates"])[["service_id", "score"]]
    ranked.columns = ["candidate_service_id", "upload_score"]
    ranked["upload_exceedance"] = float(signal["incident_exceedance"] or 0.0)
    return ranked


def build_case(label: CaseLabel) -> str:
    target = OUT / "cases" / f"{label.case}.parquet"
    if target.exists():
        return label.case
    case = convert_case(RAW, label.case, label.system_id)
    frames = []
    for placebo, part in ((False, case), (True, case.healthy_half())):
        incident_id = f"{SUITES[label.system_id]}:{label.case}" + (":placebo" if placebo else "")
        frame = extract_features(part, incident_id, DetectorParams()).merge(
            _upload_scores(part, incident_id), on="candidate_service_id", how="outer"
        )
        frame["incident_id"] = incident_id
        frame["_placebo"] = placebo
        frames.append(frame.fillna({"upload_score": 0.0}))
    table = pd.concat(frames, ignore_index=True)
    table["_label"] = (
        (table["candidate_service_id"] == label.root_service_id) & ~table["_placebo"]
    ).astype("int64")
    table["_root"] = label.root_service_id
    table["_fault"] = label.fault
    table["_suite"] = SUITES[label.system_id]
    table["_event_group"] = f"{label.root_service_id}:{label.fault}"
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".tmp")
    table.to_parquet(partial, index=False, compression="zstd")
    partial.replace(target)
    return label.case


def _is_downloaded(label: CaseLabel) -> bool:
    folder = RAW / "cases" / label.case
    needed = [f"{p}_{n}.parquet" for p in ("normal", "abnormal") for n in ("traces", "logs")]
    needed += ["normal_metrics.parquet", "abnormal_metrics.parquet", "env.json"]
    return all((folder / name).exists() for name in needed)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--labels", type=Path, default=RAW)
    args = parser.parse_args()
    labels = read_single_root_labels(args.labels)
    started = time.time()
    with ProcessPoolExecutor(args.workers) as pool:
        waiting = {label.case: label for label in labels}
        jobs = {}
        finished = 0
        while waiting or jobs:
            for label in [x for x in waiting.values() if _is_downloaded(x)]:
                jobs[pool.submit(build_case, waiting.pop(label.case))] = label.case
            if not jobs:
                time.sleep(20)
                continue
            try:
                done = next(as_completed(list(jobs), timeout=20))
            except TimeoutError:
                continue
            jobs.pop(done)
            done.result()
            finished += 1
            if finished % 20 == 0:
                minutes = (time.time() - started) / 60
                print(f"{finished}/{len(labels)} after {minutes:.0f} min", flush=True)
    files = [OUT / "cases" / f"{label.case}.parquet" for label in labels]
    table = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    table.to_parquet(OUT / "features.parquet", index=False, compression="zstd")
    print(f"Wrote {table['incident_id'].nunique()} windows, {len(table)} rows")


if __name__ == "__main__":
    main()
