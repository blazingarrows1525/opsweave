"""Extract RE3-OB code-level fault features and run zero-shot RE2-OB -> RE3-OB transfer."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from opsweave.config.settings import EvaluationConfig
from opsweave.evaluation.metrics import aggregate_ranking_metrics, ranking_metrics_for_case
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf, _make_lr_pipeline
from opsweave.fusion.multimodal_runner import (
    _feature_groups,
    extract_re2ob_multimodal_features,
    run_re2ob_ablations,
)


def _score_table(
    df: pd.DataFrame, scores: np.ndarray, seed: int = 42
) -> tuple[dict[str, object], dict[str, object]]:
    tmp = df[["incident_id", "candidate_service_id", "_label", "_fault"]].copy()
    tmp["_s"] = scores
    rows: list[dict[str, float]] = []
    by_fault: dict[str, list[dict[str, float]]] = {}
    for _, g in tmp.groupby("incident_id", sort=True):
        pos = g[g["_label"] == 1]
        if pos.empty:
            continue
        gt = str(pos["candidate_service_id"].iloc[0])
        flt = str(pos["_fault"].iloc[0])
        sc_map = {str(s): float(v) for s, v in zip(g["candidate_service_id"], g["_s"], strict=True)}
        r = ranking_metrics_for_case(sc_map, gt)
        rows.append(r)
        by_fault.setdefault(flt, []).append(r)
    return (
        aggregate_ranking_metrics(rows, bootstrap_samples=1000, seed=seed),
        {
            f: aggregate_ranking_metrics(fr, bootstrap_samples=1000, seed=seed)
            for f, fr in sorted(by_fault.items())
        },
    )


def main() -> None:
    cfg = EvaluationConfig(
        experiment_id="exp_re3ob_code_faults_v1",
        data_config=Path("configs/data/rcaeval_re3ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re3ob"),
        output_dir=Path("experiments/fusion/re3ob_v1"),
        artifacts_dir=Path("artifacts/re3ob_v1"),
    )
    re3_df, re3_meta = extract_re2ob_multimodal_features(
        raw_dir=Path("data/raw/rcaeval_re3ob"),
        source_dataset="RE3-OB",
        system_id="ob",
        detector_params=cfg.detector_params,
        out_dir=Path("experiments/fusion/re3ob_v1"),
        seed=cfg.random_seed,
        use_drain3=True,
    )
    # Within-RE3-OB grouped CV ablations
    in_re3 = run_re2ob_ablations(re3_df, re3_meta, cfg, Path("experiments/fusion/re3ob_v1"))

    # Zero-shot OOD transfer: train on RE2-OB infra faults -> test on RE3-OB code-level faults
    re2_df = pd.read_parquet("experiments/fusion/re2ob_full_v1/multimodal_features.parquet")
    groups_re2 = _feature_groups(list(re2_df.columns))
    groups_re3 = _feature_groups(list(re3_df.columns))
    transfer: dict[str, object] = {}
    for exp_key in (
        "E1_metrics_only",
        "E2_logs_only",
        "E3_traces_only",
        "E5_metrics_logs_traces",
        "E6_all_plus_topology",
    ):
        shared = sorted(set(groups_re2[exp_key]) & set(groups_re3[exp_key]))
        x_tr = re2_df[shared].fillna(0.0).to_numpy(dtype="float64")
        y_tr = re2_df["_label"].to_numpy(dtype="int64")
        g_tr = re2_df["_event_group"].to_numpy()
        x_te = re3_df[shared].fillna(0.0).to_numpy(dtype="float64")

        models = {
            "M4a_logreg": _make_lr_pipeline(cfg, class_weight="balanced").fit(x_tr, y_tr),
            "M4b_lightgbm": _make_lgbm_clf(cfg).fit(x_tr, y_tr),
            "M4c_logreg_platt": _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg),
        }
        exp_res: dict[str, object] = {}
        for m_name, mdl in models.items():
            probs = np.asarray(mdl.predict_proba(x_te), dtype="float64")[:, 1]
            ov, bf = _score_table(re3_df, probs, seed=cfg.random_seed)
            exp_res[m_name] = {"overall": ov, "per_fault": bf}
        transfer[exp_key] = exp_res

    out = {
        "experiment_id": "exp_re2ob_to_re3ob_ood_transfer_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "re3_meta": re3_meta,
        "re2_to_re3_zero_shot": transfer,
        "within_re3_event_grouped_e6_platt": in_re3["ablations"]["event_grouped"][
            "E6_all_plus_topology"
        ]["M4c_logreg_platt"]["overall"],
    }
    out_p = Path("experiments/fusion/re3ob_v1/ood_transfer_results.json")
    out_p.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "case_count": re3_meta["case_count"],
                "transfer_e6_platt": transfer["E6_all_plus_topology"]["M4c_logreg_platt"][
                    "overall"
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
