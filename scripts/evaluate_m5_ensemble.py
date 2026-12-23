"""CLI: evaluate M5A calibrated ensemble & unsupervised modality-gated router."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from opsweave.config.settings import EvaluationConfig
from opsweave.fusion.ensemble import evaluate_m5a_cv, evaluate_m5a_transfer


def main() -> None:
    t0 = time.perf_counter()
    cfg = EvaluationConfig(
        experiment_id="exp_m5a_modality_gated_ensemble_v1",
        data_config=Path("configs/data/rcaeval_re2ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob"),
        output_dir=Path("experiments/fusion/m5a_ensemble_v1"),
        artifacts_dir=Path("artifacts/m5a_ensemble_v1"),
    )
    re2_ob = pd.read_parquet("experiments/fusion/re2ob_full_v1/multimodal_features.parquet")
    re3_ob = pd.read_parquet("experiments/fusion/re3ob_v1/multimodal_features.parquet")

    report: dict[str, object] = {
        "experiment_id": cfg.experiment_id,
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE3-OB",
        "incident_count": int(re2_ob["incident_id"].nunique() + re3_ob["incident_id"].nunique()),
        "re2ob_event_grouped": evaluate_m5a_cv(re2_ob, "_event_group", cfg),
        "re2ob_leave_one_fault_out": evaluate_m5a_cv(re2_ob, "_fault", cfg),
        "re2ob_leave_one_service_out": evaluate_m5a_cv(re2_ob, "_service_group", cfg),
        "zero_shot_re2ob_to_re3ob": evaluate_m5a_transfer(re2_ob, re3_ob, cfg),
        "within_re3ob_event_grouped": evaluate_m5a_cv(re3_ob, "_event_group", cfg),
    }

    # Include RE2-SS / RE3-SS / RE3-TT automatically if already extracted
    for label, rel in (
        ("re2ss", "experiments/fusion/re2ss_full_v1/multimodal_features.parquet"),
        ("re3ss", "experiments/fusion/re3ss_v1/multimodal_features.parquet"),
        ("re3tt", "experiments/fusion/re3tt_v1/multimodal_features.parquet"),
        ("re2tt", "experiments/fusion/re2tt_full_v1/multimodal_features.parquet"),
    ):
        p = Path(rel)
        if p.exists():
            sdf = pd.read_parquet(p)
            report[f"{label}_event_grouped"] = evaluate_m5a_cv(sdf, "_event_group", cfg)
            if label == "re3tt":
                report["zero_shot_re2ob_to_re3tt"] = evaluate_m5a_transfer(re2_ob, sdf, cfg)
            if label == "re2ss":
                report["zero_shot_re2ob_to_re2ss"] = evaluate_m5a_transfer(re2_ob, sdf, cfg)

    report["runtime_seconds"] = round(time.perf_counter() - t0, 3)
    out_p = cfg.output_dir / "results.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    # Compact console summary
    for sec in ("re2ob_event_grouped", "re2ob_leave_one_service_out", "zero_shot_re2ob_to_re3ob"):
        block = report[sec]
        assert isinstance(block, dict)
        print(f"=== {sec} (weights={block['mean_gate_weights']}) ===")
        for m, mv in block["models"].items():
            o = mv["overall"]
            print(
                f"  {m:28s} acc1={o['acc_at_1']:.4f} acc3={o['acc_at_3']:.4f} "
                f"mrr={o['mrr']:.4f} bss={o['brier_skill_vs_const']:.4f} "
                f"ece={o['ece_10bin']:.4f}"
            )


if __name__ == "__main__":
    main()
