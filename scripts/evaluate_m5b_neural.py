"""CLI: evaluate M5B compact PyTorch CrossModalGatedMLP across all 6 multimodal suites."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from opsweave.config.settings import EvaluationConfig
from opsweave.fusion.neural_ranker import evaluate_m5b_cv, evaluate_m5b_transfer


def main() -> None:
    t0 = time.perf_counter()
    cfg = EvaluationConfig(
        experiment_id="exp_m5b_cross_modal_mlp_v1",
        data_config=Path("configs/data/rcaeval_re2ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob"),
        output_dir=Path("experiments/fusion/m5b_neural_v1"),
        artifacts_dir=Path("artifacts/m5b_neural_v1"),
    )
    re2_ob = pd.read_parquet("experiments/fusion/re2ob_full_v1/multimodal_features.parquet")
    re2_ss = pd.read_parquet("experiments/fusion/re2ss_full_v1/multimodal_features.parquet")
    re2_tt = pd.read_parquet("experiments/fusion/re2tt_full_v1/multimodal_features.parquet")
    re3_ob = pd.read_parquet("experiments/fusion/re3ob_v1/multimodal_features.parquet")
    re3_ss = pd.read_parquet("experiments/fusion/re3ss_v1/multimodal_features.parquet")
    re3_tt = pd.read_parquet("experiments/fusion/re3tt_v1/multimodal_features.parquet")

    re2_all = pd.concat([re2_ob, re2_ss, re2_tt], ignore_index=True)
    re3_all = pd.concat([re3_ob, re3_ss, re3_tt], ignore_index=True)

    report: dict[str, object] = {
        "experiment_id": cfg.experiment_id,
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": 360,
        "re2ob_event_grouped": evaluate_m5b_cv(re2_ob, "_event_group", cfg),
        "re2ob_leave_one_fault_out": evaluate_m5b_cv(re2_ob, "_fault", cfg),
        "re2ob_leave_one_service_out": evaluate_m5b_cv(re2_ob, "_service_group", cfg),
        "re2ss_event_grouped": evaluate_m5b_cv(re2_ss, "_event_group", cfg),
        "re2tt_event_grouped": evaluate_m5b_cv(re2_tt, "_event_group", cfg),
        "re2tt_leave_one_service_out": evaluate_m5b_cv(re2_tt, "_service_group", cfg),
        "re2tt_e11_drop_traces": evaluate_m5b_cv(
            re2_tt, "_event_group", cfg, zero_test_prefixes=("trace_", "topo_")
        ),
        "re3ob_event_grouped": evaluate_m5b_cv(re3_ob, "_event_group", cfg),
        "re3ss_event_grouped": evaluate_m5b_cv(re3_ss, "_event_group", cfg),
        "re3tt_event_grouped": evaluate_m5b_cv(re3_tt, "_event_group", cfg),
        "zero_shot_re2ob_to_re3ob": evaluate_m5b_transfer(re2_ob, re3_ob, cfg),
        "zero_shot_re2ob_to_re2ss": evaluate_m5b_transfer(re2_ob, re2_ss, cfg),
        "zero_shot_re2tt_to_re2ss": evaluate_m5b_transfer(re2_tt, re2_ss, cfg),
        "loso_re2_holdout_ob": evaluate_m5b_transfer(
            pd.concat([re2_ss, re2_tt], ignore_index=True), re2_ob, cfg
        ),
        "loso_re2_holdout_ss": evaluate_m5b_transfer(
            pd.concat([re2_ob, re2_tt], ignore_index=True), re2_ss, cfg
        ),
        "loso_re2_holdout_tt": evaluate_m5b_transfer(
            pd.concat([re2_ob, re2_ss], ignore_index=True), re2_tt, cfg
        ),
        "pooled_re2_to_re3": evaluate_m5b_transfer(re2_all, re3_all, cfg),
    }
    report["runtime_seconds"] = round(time.perf_counter() - t0, 3)
    out_p = cfg.output_dir / "results.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for k, v in report.items():
        if isinstance(v, dict) and "overall" in v:
            o = v["overall"]
            m = v.get("runtime_meta", {})
            print(
                f"{k:28s} acc1={o['acc_at_1']:.4f} acc3={o['acc_at_3']:.4f} "
                f"mrr={o['mrr']:.4f} bss={o['brier_skill_vs_const']:.4f} "
                f"ece={o['ece_10bin']:.4f} dev={m.get('device')} "
                f"vram={m.get('peak_vram_allocated_mib')}MiB"
            )
    print(f"Total runtime: {report['runtime_seconds']}s")


if __name__ == "__main__":
    main()
