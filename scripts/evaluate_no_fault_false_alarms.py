"""E12-offline: measure false alarms on fault-free RCAEval windows and calibrate the gate."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from opsweave.evaluation.no_fault import (
    CANDIDATE_STATISTICS,
    build_matched_trials,
    evaluate_calibrated_gate,
    grouped_splits,
    leave_one_system_out_splits,
    placebo_threshold,
    served_gate_answers,
    summarise_gate,
    wilson_interval,
)
from opsweave.verification.verifier import HEALTHY_EXCEEDANCE_THRESHOLD

SUITES = ("re1ob", "re1ss", "re1tt")
ALPHAS = (0.05, 0.10, 0.20)
MULTIMODAL_RUNS = (
    "re2ob_full_v1",
    "re2ss_full_v1",
    "re2tt_full_v1",
    "re3ob_v1",
    "re3ss_v1",
    "re3tt_v1",
)
OOF_PREDICTIONS = Path("artifacts/m5_prod_v1/oof_predictions.parquet")
OUT = Path("experiments/evaluation/e12_offline_no_fault_v1/results.json")


def collect_trials() -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for suite in SUITES:
        root = Path(f"data/processed/rcaeval_{suite}")
        incidents = pd.read_parquet(root / "incidents.parquet")
        for inc in incidents.to_dict(orient="records"):
            long_df = pd.read_parquet(
                root / "metrics_long" / f"{inc['source_case_id']}.parquet",
                columns=[
                    "original_timestamp_raw",
                    "service_id",
                    "metric_name",
                    "value",
                    "window_phase",
                ],
            )
            trials = build_matched_trials(long_df)
            if trials is None:
                raise RuntimeError(f"Window too short for {inc['incident_id']}")
            row: dict[str, Any] = {
                "incident_id": inc["incident_id"],
                "system": suite,
                "event_group": inc["split_group_event"],
                "fault_top1_correct": trials["fault"]["cusum_max"].idxmax()
                == inc["ground_truth_root_cause_service_id"],
            }
            for name, stats in trials.items():
                row[f"{name}_served_answers"] = served_gate_answers(stats)
                for stat in CANDIDATE_STATISTICS:
                    row[f"{name}_{stat}"] = float(stats[stat].max())
            rows.append(row)
        print(suite, "done", len(rows), flush=True)
    return pd.DataFrame(rows)


def served_multimodal_accuracy() -> dict[str, Any]:
    """Accuracy of answered RE2/RE3 incidents, split by whether metrics alone look healthy."""
    oof = pd.read_parquet(OOF_PREDICTIONS)
    groups: dict[str, list[bool]] = {"metrics_within_healthy_range": [], "metrics_above_range": []}
    for run in MULTIMODAL_RUNS:
        features = pd.read_parquet(Path("experiments/fusion") / run / "multimodal_features.parquet")
        for incident_id, g in features.groupby("incident_id"):
            ranked = oof[oof["incident_id"] == incident_id].nlargest(2, "prob_calibrated")
            top, second = ranked["prob_calibrated"].tolist()
            # The served sufficiency rule: minimum top score and minimum margin.
            if top < 0.35 or top - second < 0.10:
                continue
            quiet = float(g["faulty_tp_rate"].max()) <= HEALTHY_EXCEEDANCE_THRESHOLD
            truth = g.loc[g["_label"] == 1, "candidate_service_id"].iloc[0]
            groups["metrics_within_healthy_range" if quiet else "metrics_above_range"].append(
                bool(ranked["candidate_service_id"].iloc[0] == truth)
            )
    return {
        name: {
            "count": sum(hits),
            "n": len(hits),
            "rate": round(sum(hits) / len(hits), 4),
            "ci95": list(wilson_interval(sum(hits), len(hits))),
        }
        for name, hits in groups.items()
    }


def main() -> None:
    t0 = time.perf_counter()
    df = collect_trials()
    grouped, loso = grouped_splits(df), leave_one_system_out_splits(df)
    served = summarise_gate(
        df,
        df["placebo_served_answers"].to_numpy(dtype=bool),
        df["fault_served_answers"].to_numpy(dtype=bool),
    )
    served["by_system"] = {
        s: summarise_gate(
            g,
            g["placebo_served_answers"].to_numpy(dtype=bool),
            g["fault_served_answers"].to_numpy(dtype=bool),
        )
        for s, g in df.groupby("system")
    }
    calibrated = {
        stat: {
            f"alpha_{a:.2f}": {
                "event_grouped_cv": evaluate_calibrated_gate(df, stat, alpha=a, splits=grouped),
                "leave_one_system_out": evaluate_calibrated_gate(df, stat, alpha=a, splits=loso),
            }
            for a in ALPHAS
        }
        for stat in CANDIDATE_STATISTICS
    }
    report = {
        "experiment_id": "exp_e12_offline_no_fault_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "source_dataset": "RE1-OB,RE1-SS,RE1-TT",
        "source_revision": "phamquiluan/RCAEval@8b6c06a7a15bcecdbf70b611a13b789c5925dc17",
        "incident_count": len(df),
        "design": (
            "Matched placebo trials. Placebo: first half of the healthy window as baseline, second "
            "half as test. Fault: second healthy half as baseline, equal length after injection as "
            "test. Thresholds fitted on calibration-fold placebos only."
        ),
        "limitations": [
            "Metrics only; RE2/RE3 raw logs and traces were not replayed.",
            "Offline replay of benchmark telemetry, not live OpenTelemetry Demo trials (E12).",
            "Healthy windows are 180-1050 s long and come from three demo systems.",
        ],
        "served_gate_before_fix": served,
        "calibrated_absolute_gate": calibrated,
        "deployed_policy_after_fix": {
            name: evaluate_calibrated_gate(
                df, "faulty_tp_rate", alpha=0.05, splits=splits, with_margin_rule=True
            )
            for name, splits in (("event_grouped_cv", grouped), ("leave_one_system_out", loso))
        },
        "served_multimodal_top1_when_answering": served_multimodal_accuracy(),
        "pooled_thresholds": {
            stat: {
                f"alpha_{a:.2f}": placebo_threshold(
                    df[f"placebo_{stat}"].to_numpy(dtype="float64"), a
                )
                for a in ALPHAS
            }
            for stat in CANDIDATE_STATISTICS
        },
        "placebo_quantiles": {
            stat: {
                str(q): round(float(np.quantile(df[f"placebo_{stat}"], q)), 4)
                for q in (0.1, 0.5, 0.9, 0.95)
            }
            for stat in CANDIDATE_STATISTICS
        },
        "runtime_seconds": round(time.perf_counter() - t0, 1),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
