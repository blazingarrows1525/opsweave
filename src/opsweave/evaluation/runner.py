"""Reproducible Milestone 1 evaluation runner for M0/M1/M4 metrics baselines."""

from __future__ import annotations

import json
import platform
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from opsweave.common.logging import get_logger
from opsweave.common.security import ensure_within_directory, sha256_file
from opsweave.config.settings import EvaluationConfig
from opsweave.evaluation.metrics import (
    aggregate_ranking_metrics,
    expected_calibration_error,
    ranking_metrics_for_case,
)
from opsweave.evaluation.splits import assert_no_group_overlap
from opsweave.metrics.detectors import FEATURE_SET_VERSION, analyze_case_metrics

logger = get_logger(__name__)

_NON_FEATURE_COLS = {"incident_id", "candidate_service_id"}


def _git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        )
        return out.strip()
    except Exception:
        return "UNCOMMITTED"


def _evaluate_score_dict(
    scores_by_case: dict[str, dict[str, float]],
    inc_meta: dict[str, dict[str, str]],
    *,
    exclude_prefixes: set[str],
    bootstrap_samples: int,
    seed: int,
) -> tuple[dict[str, object], dict[str, dict[str, object]]]:
    rows: list[dict[str, float]] = []
    by_fault: dict[str, list[dict[str, float]]] = {}
    for inc_id in sorted(scores_by_case.keys()):
        raw_scores = scores_by_case[inc_id]
        filtered = {
            svc: val
            for svc, val in raw_scores.items()
            if svc.split(":", 1)[-1].lower() not in exclude_prefixes
        }
        gt = inc_meta[inc_id]["gt"]
        row = ranking_metrics_for_case(filtered, gt)
        rows.append(row)
        by_fault.setdefault(inc_meta[inc_id]["fault"], []).append(row)

    overall = aggregate_ranking_metrics(rows, bootstrap_samples=bootstrap_samples, seed=seed)
    fault_summary = {
        fault: aggregate_ranking_metrics(f_rows, bootstrap_samples=bootstrap_samples, seed=seed)
        for fault, f_rows in sorted(by_fault.items())
    }
    return overall, fault_summary


def _run_supervised_cv(
    features_df: pd.DataFrame,
    incidents_df: pd.DataFrame,
    fold_map: dict[str, int],
    group_col: str,
    cfg: EvaluationConfig,
) -> tuple[dict[str, dict[str, dict[str, float]]], dict[str, dict[str, float]]]:
    """Run strictly grouped CV for M0c frequency prior, M4a LogReg, and M4b LightGBM."""
    inc_ids = incidents_df["incident_id"].astype(str).tolist()
    groups = incidents_df[group_col].astype(str).tolist()
    assert_no_group_overlap(inc_ids, groups, fold_map)

    gt_map = dict(
        zip(
            incidents_df["incident_id"].astype(str),
            incidents_df["ground_truth_root_cause_service_id"].astype(str),
            strict=True,
        )
    )
    feat_cols = [c for c in features_df.columns if c not in _NON_FEATURE_COLS]
    df = features_df.copy()
    df["_label"] = [
        1 if str(s) == gt_map[str(i)] else 0
        for i, s in zip(df["incident_id"], df["candidate_service_id"], strict=True)
    ]
    df["_fold"] = [fold_map[str(i)] for i in df["incident_id"]]

    preds: dict[str, dict[str, dict[str, float]]] = {
        "M0c_frequency_prior": {},
        "M4a_metrics_logreg": {},
        "M4b_metrics_lightgbm": {},
    }
    y_true_all: list[int] = []
    prob_lr_all: list[float] = []
    prob_lgb_all: list[float] = []

    for fold_idx in sorted(set(fold_map.values())):
        train_df = df[df["_fold"] != fold_idx]
        test_df = df[df["_fold"] == fold_idx]

        # M0c: root-cause frequency prior computed strictly from training fold
        train_inc_gts = train_df[train_df["_label"] == 1]["candidate_service_id"].value_counts()
        total_train_inc = max(1, int(train_df["incident_id"].nunique()))
        prior_map = {str(k): float(v / total_train_inc) for k, v in train_inc_gts.items()}

        x_train = train_df[feat_cols].to_numpy(dtype="float64")
        y_train = train_df["_label"].to_numpy(dtype="int64")
        x_test = test_df[feat_cols].to_numpy(dtype="float64")
        y_test = test_df["_label"].to_numpy(dtype="int64")

        lr_pipe = Pipeline(
            [
                ("scaler", StandardScaler()),
                (
                    "clf",
                    LogisticRegression(
                        C=cfg.supervised_params.logreg_c,
                        max_iter=cfg.supervised_params.logreg_max_iter,
                        class_weight="balanced",
                        random_state=cfg.random_seed,
                    ),
                ),
            ]
        )
        lr_pipe.fit(x_train, y_train)
        p_lr = lr_pipe.predict_proba(x_test)[:, 1]

        lgbm_clf = lgb.LGBMClassifier(
            n_estimators=cfg.supervised_params.lgbm_n_estimators,
            learning_rate=cfg.supervised_params.lgbm_learning_rate,
            num_leaves=cfg.supervised_params.lgbm_num_leaves,
            min_child_samples=cfg.supervised_params.lgbm_min_child_samples,
            class_weight="balanced",
            random_state=cfg.random_seed,
            n_jobs=1,
            verbose=-1,
        )
        lgbm_clf.fit(x_train, y_train)
        p_lgb = np.asarray(lgbm_clf.predict_proba(x_test), dtype="float64")[:, 1]

        y_true_all.extend(y_test.tolist())
        prob_lr_all.extend(p_lr.tolist())
        prob_lgb_all.extend(p_lgb.tolist())

        for inc_id, svc_id, plr, plgb in zip(
            test_df["incident_id"].astype(str),
            test_df["candidate_service_id"].astype(str),
            p_lr.tolist(),
            p_lgb.tolist(),
            strict=True,
        ):
            preds["M0c_frequency_prior"].setdefault(inc_id, {})[svc_id] = prior_map.get(svc_id, 0.0)
            preds["M4a_metrics_logreg"].setdefault(inc_id, {})[svc_id] = float(plr)
            preds["M4b_metrics_lightgbm"].setdefault(inc_id, {})[svc_id] = float(plgb)

    y_arr = np.asarray(y_true_all, dtype="float64")
    lr_arr = np.asarray(prob_lr_all, dtype="float64")
    lgb_arr = np.asarray(prob_lgb_all, dtype="float64")
    calibration = {
        "M4a_metrics_logreg": {
            "brier_score": round(float(brier_score_loss(y_arr, lr_arr)), 6),
            "ece_10bin": expected_calibration_error(y_arr, lr_arr, n_bins=10),
        },
        "M4b_metrics_lightgbm": {
            "brier_score": round(float(brier_score_loss(y_arr, lgb_arr)), 6),
            "ece_10bin": expected_calibration_error(y_arr, lgb_arr, n_bins=10),
        },
    }
    return preds, calibration


def run_metrics_baseline_evaluation(cfg: EvaluationConfig) -> dict[str, object]:
    """Execute Milestone 1 M0/M1/M4 evaluation and persist reproducible artefacts."""
    t0 = time.perf_counter()
    incidents_path = cfg.processed_dir / "incidents.parquet"
    lineage_path = cfg.processed_dir / "lineage.json"
    parts_dir = cfg.processed_dir / "metrics_long"

    incidents_df = pd.read_parquet(incidents_path).sort_values("incident_id")
    lineage = json.loads(lineage_path.read_text(encoding="utf-8"))
    dataset_name = str(lineage["dataset_name"])
    split_path = Path("data/manifests") / f"{dataset_name}_splits.json"
    split_manifest = json.loads(split_path.read_text(encoding="utf-8"))

    inc_meta: dict[str, dict[str, str]] = {}
    unsupervised_scores: dict[str, dict[str, dict[str, float]]] = {}
    feat_frames: list[pd.DataFrame] = []
    rc_delays: list[float] = []
    rc_missed_delay = 0
    total_norm_fp = 0.0
    total_norm_pts = 0.0
    total_fault_tp = 0.0
    total_fault_pts = 0.0

    for row in incidents_df.to_dict(orient="records"):
        inc_id = str(row["incident_id"])
        case_id = str(row["source_case_id"])
        gt = str(row["ground_truth_root_cause_service_id"])
        fault = str(row["fault_type"])
        inc_meta[inc_id] = {"gt": gt, "fault": fault}

        part_path = ensure_within_directory(parts_dir, parts_dir / f"{case_id}.parquet")
        long_df = pd.read_parquet(part_path)
        res = analyze_case_metrics(
            long_df, incident_id=inc_id, params=cfg.detector_params, seed=cfg.random_seed
        )
        feat_frames.append(res.candidate_features)
        for model_id, score_map in res.scores_by_detector.items():
            unsupervised_scores.setdefault(model_id, {})[inc_id] = score_map

        gt_delay = res.rc_detection_delay_s.get(gt)
        if gt_delay is not None:
            rc_delays.append(gt_delay)
        else:
            rc_missed_delay += 1

        if gt in res.point_metrics_by_service:
            pm = res.point_metrics_by_service[gt]
            total_norm_fp += pm["normal_fp_hits"]
            total_norm_pts += pm["normal_points"]
            total_fault_tp += pm["faulty_tp_hits"]
            total_fault_pts += pm["faulty_points"]

    features_df = pd.concat(feat_frames, ignore_index=True)
    infra_prefixes = {p.strip().lower() for p in cfg.infra_noise_prefixes}

    results_all_entities: dict[str, object] = {}
    results_infra_filtered: dict[str, object] = {}
    per_fault_all: dict[str, object] = {}
    for model_id, sc_map in sorted(unsupervised_scores.items()):
        overall, by_fault = _evaluate_score_dict(
            sc_map,
            inc_meta,
            exclude_prefixes=set(),
            bootstrap_samples=cfg.bootstrap_samples,
            seed=cfg.random_seed,
        )
        overall_filt, _ = _evaluate_score_dict(
            sc_map,
            inc_meta,
            exclude_prefixes=infra_prefixes,
            bootstrap_samples=cfg.bootstrap_samples,
            seed=cfg.random_seed,
        )
        results_all_entities[model_id] = overall
        results_infra_filtered[model_id] = overall_filt
        per_fault_all[model_id] = by_fault

    supervised_by_scheme: dict[str, object] = {}
    group_col_map = {
        "event_grouped": "split_group_event",
        "leave_one_fault_out": "split_group_fault",
        "leave_one_service_out": "split_group_service",
    }
    for scheme_name, scheme_data in split_manifest["schemes"].items():
        fold_map = {str(k): int(v) for k, v in scheme_data["folds"].items()}
        sup_preds, calibration = _run_supervised_cv(
            features_df, incidents_df, fold_map, group_col_map[scheme_name], cfg
        )
        scheme_all: dict[str, object] = {}
        scheme_filt: dict[str, object] = {}
        scheme_fault: dict[str, object] = {}
        for model_id, sc_map in sorted(sup_preds.items()):
            ov, bf = _evaluate_score_dict(
                sc_map,
                inc_meta,
                exclude_prefixes=set(),
                bootstrap_samples=cfg.bootstrap_samples,
                seed=cfg.random_seed,
            )
            ov_f, _ = _evaluate_score_dict(
                sc_map,
                inc_meta,
                exclude_prefixes=infra_prefixes,
                bootstrap_samples=cfg.bootstrap_samples,
                seed=cfg.random_seed,
            )
            scheme_all[model_id] = ov
            scheme_filt[model_id] = ov_f
            scheme_fault[model_id] = bf
        supervised_by_scheme[scheme_name] = {
            "n_splits": scheme_data["n_splits"],
            "n_groups": scheme_data["n_groups"],
            "all_observed_entities": scheme_all,
            "infra_filtered_diagnostic": scheme_filt,
            "per_fault_all_entities": scheme_fault,
            "calibration_note": (
                "Probabilities use class_weight='balanced'; raw scores must NOT be interpreted "
                "as calibrated event probabilities without post-hoc calibration."
            ),
            "calibration_metrics": calibration,
        }

    elapsed_s = round(time.perf_counter() - t0, 3)
    tp = total_fault_tp
    fp = total_norm_fp
    fn = total_fault_pts - total_fault_tp
    pt_precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    pt_recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    pt_f1 = (
        2.0 * pt_precision * pt_recall / (pt_precision + pt_recall)
        if (pt_precision + pt_recall) > 0
        else 0.0
    )

    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    feat_path = cfg.output_dir / "candidate_features.parquet"
    features_df.to_parquet(feat_path, index=False, compression="zstd")

    lock_path = Path("uv.lock")
    report: dict[str, object] = {
        "experiment_id": cfg.experiment_id,
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "git_commit": _git_commit(),
        "dataset_name": dataset_name,
        "source_dataset": lineage["source_dataset"],
        "manifest_id": lineage["manifest_id"],
        "hf_revision": lineage["hf_revision"],
        "split_hash_sha256": split_manifest["split_hash_sha256"],
        "feature_set_version": FEATURE_SET_VERSION,
        "random_seed": cfg.random_seed,
        "env_lock_sha256": sha256_file(lock_path) if lock_path.exists() else "MISSING",
        "hardware": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "device": "cpu",
            "gpu_used": False,
        },
        "runtime_seconds": elapsed_s,
        "incident_count": len(incidents_df),
        "candidate_row_count": len(features_df),
        "candidate_features_sha256": sha256_file(feat_path),
        "rc_point_detection_robust_z": {
            "threshold": cfg.detector_params.zscore_threshold,
            "normal_fp_rate": round(total_norm_fp / total_norm_pts, 6) if total_norm_pts else 0.0,
            "faulty_tp_rate": round(total_fault_tp / total_fault_pts, 6)
            if total_fault_pts
            else 0.0,
            "precision": round(pt_precision, 4),
            "recall": round(pt_recall, 4),
            "f1": round(pt_f1, 4),
            "median_detection_delay_s": round(float(np.median(rc_delays)), 2)
            if rc_delays
            else None,
            "p90_detection_delay_s": round(float(np.quantile(rc_delays, 0.9)), 2)
            if rc_delays
            else None,
            "detected_cases": len(rc_delays),
            "missed_cases": rc_missed_delay,
        },
        "unsupervised_all_observed_entities": results_all_entities,
        "unsupervised_infra_filtered_diagnostic": results_infra_filtered,
        "unsupervised_per_fault_all_entities": per_fault_all,
        "supervised_cv": supervised_by_scheme,
        "excluded_infra_prefixes_diagnostic_only": sorted(infra_prefixes),
    }

    out_json = cfg.output_dir / "results.json"
    out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    logger.info("evaluation_complete", output=str(out_json), elapsed_s=elapsed_s)
    return report
