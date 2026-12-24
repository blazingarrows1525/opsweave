"""Export the facts shown on the public landing page. Nothing in the output is typed by hand.

* ``gate``: the real read-only pipeline is run on the bundled synthetic incident once for every
  combination of signals, and once on its healthy hours, so the page can show when it answers and
  when it says there is not enough evidence.
* ``cases``: one entry per leak-free benchmark case, derived from the out-of-fold predictions whose
  SHA-256 is recorded in the tracked ``results.json``. The accuracy is recomputed and must match.
* ``numbers``: headline figures copied from tracked experiment files, each with its source.

``upload_facts.json`` holds the false alarms of the upload formula, which the app shows next to the
upload form and in reports with a short baseline.

Run after ``scripts/export_static_demo.py``:

    uv run --no-sync python scripts/export_landing_facts.py
"""

from __future__ import annotations

import hashlib
import itertools
import json
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

from opsweave.agents.workflow import build_investigation_graph
from opsweave.ingestion.generic.adapter import build_signal_input_from_files
from opsweave.retrieval.hybrid import build_runbook_index

ALERT = 1_730_000_240.0
SIGNALS = ("metrics", "logs", "traces")
POLICY = {"min_top_score": 0.35, "min_margin": 0.10, "min_modalities": 1}
INCIDENT = Path("examples/quickstart_incident")
RESULTS = Path("experiments/fusion/m5_prod_oof_v4/results.json")
PREDICTIONS = Path("artifacts/m5_prod_v4/oof_predictions.parquet")
OPENRCA = Path("experiments/evaluation/openrca2_external_v1/part1_existing.json")
LONG_BASELINE = Path("experiments/evaluation/m23_upload_scorer_v1/results.json")
OUT = Path("frontend/public/demo/landing.json")
UPLOADS_OUT = Path("frontend/public/demo/upload_facts.json")


def _investigate(
    graph: Any,
    incident_id: str,
    metrics: Path,
    logs: Path | None,
    traces: Path | None,
    alert: float,
) -> dict[str, Any]:
    signal = build_signal_input_from_files(
        incident_id=incident_id,
        metrics_path=metrics,
        logs_path=logs,
        traces_path=traces,
        alert_time=alert,
        system_id="shop",
    )
    state = graph.invoke(
        {
            "investigation_id": f"landing:{incident_id}",
            "incident_id": incident_id,
            "system_id": "shop",
            "environment": "landing_export",
            "enable_verifier": True,
            "signal_summary_input": signal,
            "sufficiency_policy": POLICY,
        },
        config={"configurable": {"thread_id": f"landing-{incident_id}"}},
    )
    report = state["report"]
    enough = report["sufficiency"]
    answered = report["status"] == "SUPPORTED_HYPOTHESIS"
    return {
        "status": report["status"],
        "answer": enough["top_candidate_service_id"].split(":")[-1] if answered else None,
        "reasons": enough["reasons"],
        "scores": [
            {"service": c["service_id"].split(":")[-1], "score": round(c["score"], 3)}
            for c in report["ranked_candidates"]
        ],
    }


def _gate(tmp: Path) -> dict[str, Any]:
    graph = build_investigation_graph(runbook_index=build_runbook_index(Path("docs/runbooks")))
    metrics, logs, traces = (
        INCIDENT / "metrics.csv",
        INCIDENT / "logs.jsonl",
        INCIDENT / "traces.csv",
    )
    frame = pd.read_csv(metrics)
    unplugged = tmp / "metrics.csv"  # a valid export that carries no metric columns
    frame[["time"]].to_csv(unplugged, index=False)

    out: dict[str, Any] = {}
    for size in range(len(SIGNALS) + 1):
        for chosen in itertools.combinations(SIGNALS, size):
            out["+".join(chosen) or "none"] = _investigate(
                graph,
                "-".join(chosen) or "none",
                metrics if "metrics" in chosen else unplugged,
                logs if "logs" in chosen else None,
                traces if "traces" in chosen else None,
                ALERT,
            )

    quiet = tmp / "quiet"
    quiet.mkdir()
    frame[frame["time"] < ALERT].to_csv(quiet / "metrics.csv", index=False)
    spans = pd.read_csv(traces)
    spans[spans["time"] < ALERT].to_csv(quiet / "traces.csv", index=False)
    lines = [ln for ln in logs.read_text(encoding="utf-8").splitlines() if ln.strip()]
    (quiet / "logs.jsonl").write_text(
        "\n".join(ln for ln in lines if json.loads(ln)["time"] < ALERT) + "\n", encoding="utf-8"
    )
    out["healthy"] = _investigate(
        graph,
        "healthy",
        quiet / "metrics.csv",
        quiet / "logs.jsonl",
        quiet / "traces.csv",
        float(frame["time"].iloc[0] + (ALERT - frame["time"].iloc[0]) / 2),
    )
    return out


def _evidence() -> dict[str, Any]:
    frame = pd.read_csv(INCIDENT / "metrics.csv")
    with (INCIDENT / "logs.jsonl").open(encoding="utf-8") as fh:
        logs = [json.loads(line) for line in fh if line.strip()]
    spans = pd.read_csv(INCIDENT / "traces.csv")
    after = spans["time"] >= ALERT
    return {
        "alert_index": int((frame["time"] < ALERT).sum()),
        "cpu": {
            name: [round(float(v), 1) for v in frame[f"{name}_cpu"]]
            for name in ("payment", "checkout")
        },
        "logs": [
            {"service": r["service"], "level": r["level"], "message": r["message"]}
            for r in logs
            if r["time"] >= ALERT
        ][:6],
        "errors": dict(
            Counter(r["service"] for r in logs if r["time"] >= ALERT and r["level"] == "ERROR")
        ),
        "p95_ms": {
            str(name): [
                round(float(group.loc[~after.loc[group.index], "duration_ms"].quantile(0.95))),
                round(float(group.loc[after.loc[group.index], "duration_ms"].quantile(0.95))),
            ]
            for name, group in spans.groupby("service")
        },
    }


def _cases(results: dict[str, Any]) -> dict[str, Any]:
    digest = hashlib.sha256(PREDICTIONS.read_bytes()).hexdigest().upper()
    recorded = results["artifact_sha256"]["oof_predictions.parquet"]
    if digest != recorded:
        raise SystemExit(f"{PREDICTIONS} does not match the hash recorded in {RESULTS}")
    frame = pd.read_parquet(PREDICTIONS)
    ordered = frame.sort_values(
        ["incident_id", "prob_calibrated", "candidate_service_id"], ascending=[True, False, True]
    )
    suites = results["dataset_name"].split(",")
    rows = []
    for incident, group in ordered.groupby("incident_id", sort=False):
        suite, name = str(incident).split(":", 1)
        service, fault, _run = name.split("_", 1)[1].rsplit("_", 2)
        first = group.iloc[0]
        rows.append(
            [
                suites.index(suite),
                service,
                fault,
                int(first["_label"]),
                str(first["candidate_service_id"]).split(":")[-1],
            ]
        )
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    right = sum(r[3] for r in rows)
    if len(rows) != results["incident_count"]:
        raise SystemExit(f"{len(rows)} cases, but {RESULTS} has {results['incident_count']}")
    for part in ("re2", "re3"):
        won = [r[3] for r in rows if suites[r[0]].lower().startswith(part)]
        published = results["accuracy"][part]["acc_at_1"]
        if round(sum(won) / len(won), 4) != published:
            raise SystemExit(f"{part}: recomputed {sum(won)}/{len(won)}, published {published}")
    return {"suites": suites, "right": right, "total": len(rows), "rows": rows}


def _uploads() -> dict[str, Any]:
    short = json.loads(OPENRCA.read_text(encoding="utf-8"))["gate_upload_formula"]
    long = json.loads(LONG_BASELINE.read_text(encoding="utf-8"))["healthy_10min_baseline"]
    return {
        "short": {
            "minutes": 2.5,
            "blamed": short["orca_healthy"]["supported"],
            "windows": short["orca_healthy"]["n"],
            "source": OPENRCA.as_posix(),
        },
        "long": {
            "minutes": long["baseline_seconds"] / 60,
            "blamed": long["formula_all_360"]["supported"],
            "windows": long["formula_all_360"]["n"],
            "source": LONG_BASELINE.as_posix(),
        },
    }


def main() -> None:
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        gate = _gate(Path(tmp))
    payload = {
        "incident": "Bundled synthetic incident (examples/quickstart_incident)",
        "gate": gate,
        "policy": POLICY,
        "evidence": _evidence(),
        "cases": _cases(results),
        "numbers": {
            "source": RESULTS.as_posix(),
            "external": results["accuracy"]["ext_pooled_538"],
            "healthy": [results["gates"]["re2_healthy"], results["gates"]["re3_healthy"]],
        },
    }
    UPLOADS_OUT.write_text(json.dumps(_uploads(), indent=2) + "\n", encoding="utf-8", newline="\n")
    OUT.write_text(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"{OUT} {OUT.stat().st_size} bytes")
    for key, value in gate.items():
        print(f"{key:22} {value['status']:26} {value['answer']}  {value['scores'][:3]}")
    print(payload["evidence"]["p95_ms"], payload["evidence"]["errors"])
    print(
        f"{payload['cases']['right']}/{payload['cases']['total']} benchmark cases right first time"
    )


if __name__ == "__main__":
    main()
