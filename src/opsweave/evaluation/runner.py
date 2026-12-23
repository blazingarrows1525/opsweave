"""Reproducible Milestone 1 evaluation runner for M0/M1/M4 metrics baselines."""

from __future__ import annotations

import ctypes
import json
import platform
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import UTC, datetime
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.model_selection import GroupKFold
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


def _process_memory_mib() -> dict[str, float | None]:
    """Return current and peak process RSS / working-set MiB using stdlib only."""
    if sys.platform == "win32":
        try:

            class _MemCounters(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = _MemCounters()
            counters.cb = ctypes.sizeof(counters)
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.windll.psapi
            psapi.GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(_MemCounters),
                wintypes.DWORD,
            ]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            ok = psapi.GetProcessMemoryInfo(
                k32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
            )
            if ok:
                return {
                    "rss_mib": round(counters.WorkingSetSize / (1024 * 1024), 2),
                    "peak_rss_mib": round(counters.PeakWorkingSetSize / (1024 * 1024), 2),
                }
        except Exception:
            return {"rss_mib": None, "peak_rss_mib": None}
    return {"rss_mib": None, "peak_rss_mib": None}


def _evaluate_score_dict(
    scores_by_case: dict[str, dict[str, float]],
    inc_meta: dict[str, dict[str, str]],
    *,
    exclude_prefixes: set[str],
    bootstrap_samples: int,
    seed: int,
    include_ids: set[str] | None = None,
) -> tuple[dict[str, object], dict[str, dict[str, object]]]:
    rows: list[dict[str, float]] = []
    by_fault: dict[str, list[dict[str, float]]] = {}
    for inc_id in sorted(scores_by_case.keys()):
        if include_ids is not None and inc_id not in include_ids:
            continue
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


def _make_lr_pipeline(cfg: EvaluationConfig, *, class_weight: str | None) -> Pipeline:
    return Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "clf",
                LogisticRegression(
                    alpha=1.0 / cfg.supervised_params.logreg_c,
                    max_iter=cfg.supervised_params.logreg_max_iter,
                    class_weight=class_weight,
                    random_state=cfg.random_seed,
                ),
            ),
        ]
    )


def _make_lgbm_clf(cfg: EvaluationConfig) -> lgb.LGBMClassifier:
    return lgb.LGBMClassifier(
        n_estimators=cfg.supervised_params.lgbm_n_estimators,
        learning_rate=cfg.supervised_params.lgbm_learning_rate,
        num_leaves=cfg.supervised_params.lgbm_num_leaves,
        min_child_samples=cfg.supervised_params.lgbm_min_child_samples,
        class_weight="balanced",
        random_state=cfg.random_seed,
        n_jobs=1,
        verbose=-1,
    )


def _fit_calibrated_lr(
    x_train: np.ndarray,
    y_train: np.ndarray,
    groups_train: np.ndarray,
    cfg: EvaluationConfig,
) -> CalibratedClassifierCV:
    unique_groups = len(set(groups_train.tolist()))
    inner_splits = min(3, unique_groups)
    base = _make_lr_pipeline(cfg, class_weight=None)
    gkf_splits = list(GroupKFold(n_splits=inner_splits).split(x_train, y_train, groups_train))
    cal = CalibratedClassifierCV(estimator=base, method="sigmoid", cv=gkf_splits)
    cal.fit(x_train, y_train)
    return cal


def _run_supervised_cv(
    features_df: pd.DataFrame,
    incidents_df: pd.DataFrame,
    fold_map: dict[str, int],
    group_col: str,
    cfg: EvaluationConfig,
) -> tuple[dict[str, dict[str, dict[str, float]]], dict[str, object]]:
    """Run strictly grouped CV for M0c prior, M4a LogReg, M4b LightGBM, M4c Platt LogReg."""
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
    event_map = dict(
        zip(
            incidents_df["incident_id"].astype(str),
            incidents_df["split_group_event"].astype(str),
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
    df["_event_group"] = [event_map[str(i)] for i in df["incident_id"]]

    preds: dict[str, dict[str, dict[str, float]]] = {
        "M0c_frequency_prior": {},
        "M4a_metrics_logreg": {},
        "M4b_metrics_lightgbm": {},
        "M4c_metrics_logreg_platt": {},
    }
    y_true_all: list[int] = []
    prob_lr_all: list[float] = []
    prob_lgb_all: list[float] = []
    prob_cal_all: list[float] = []

    for fold_idx in sorted(set(fold_map.values())):
        train_df = df[df["_fold"] != fold_idx]
        test_df = df[df["_fold"] == fold_idx]

        # M0c: root-cause frequency prior computed strictly from training fold
        train_inc_gts = train_df[train_df["_label"] == 1]["candidate_service_id"].value_counts()
        total_train_inc = max(1, int(train_df["incident_id"].nunique()))
        prior_map = {str(k): float(v / total_train_inc) for k, v in train_inc_gts.items()}

        x_train = train_df[feat_cols].to_numpy(dtype="float64")
        y_train = train_df["_label"].to_numpy(dtype="int64")
        g_train = train_df["_event_group"].to_numpy()
        x_test = test_df[feat_cols].to_numpy(dtype="float64")
        y_test = test_df["_label"].to_numpy(dtype="int64")

        lr_pipe = _make_lr_pipeline(cfg, class_weight="balanced")
        lr_pipe.fit(x_train, y_train)
        p_lr = lr_pipe.predict_proba(x_test)[:, 1]

        lgbm_clf = _make_lgbm_clf(cfg)
        lgbm_clf.fit(x_train, y_train)
        p_lgb = np.asarray(lgbm_clf.predict_proba(x_test), dtype="float64")[:, 1]

        cal_lr = _fit_calibrated_lr(x_train, y_train, g_train, cfg)
        p_cal = np.asarray(cal_lr.predict_proba(x_test), dtype="float64")[:, 1]

        y_true_all.extend(y_test.tolist())
        prob_lr_all.extend(p_lr.tolist())
        prob_lgb_all.extend(p_lgb.tolist())
        prob_cal_all.extend(p_cal.tolist())

        for inc_id, svc_id, plr, plgb, pcal in zip(
            test_df["incident_id"].astype(str),
            test_df["candidate_service_id"].astype(str),
            p_lr.tolist(),
            p_lgb.tolist(),
            p_cal.tolist(),
            strict=True,
        ):
            preds["M0c_frequency_prior"].setdefault(inc_id, {})[svc_id] = prior_map.get(svc_id, 0.0)
            preds["M4a_metrics_logreg"].setdefault(inc_id, {})[svc_id] = float(plr)
            preds["M4b_metrics_lightgbm"].setdefault(inc_id, {})[svc_id] = float(plgb)
            preds["M4c_metrics_logreg_platt"].setdefault(inc_id, {})[svc_id] = float(pcal)

    y_arr = np.asarray(y_true_all, dtype="float64")
    base_rate = float(np.mean(y_arr)) if len(y_arr) else 0.0
    brier_const = float(base_rate * (1.0 - base_rate))

    def _cal_summary(arr: np.ndarray) -> dict[str, float]:
        brier = float(brier_score_loss(y_arr, arr))
        bss = 1.0 - (brier / brier_const) if brier_const > 0 else 0.0
        return {
            "brier_score": round(brier, 6),
            "brier_skill_vs_const": round(bss, 4),
            "ece_10bin": expected_calibration_error(y_arr, arr, n_bins=10),
        }

    calibration: dict[str, object] = {
        "positive_base_rate": round(base_rate, 6),
        "constant_baseline_brier": round(brier_const, 6),
        "M4a_metrics_logreg": _cal_summary(np.asarray(prob_lr_all, dtype="float64")),
        "M4b_metrics_lightgbm": _cal_summary(np.asarray(prob_lgb_all, dtype="float64")),
        "M4c_metrics_logreg_platt": _cal_summary(np.asarray(prob_cal_all, dtype="float64")),
    }
    return preds, calibration


def _persist_model_artifacts(
    features_df: pd.DataFrame,
    incidents_df: pd.DataFrame,
    cfg: EvaluationConfig,
    report: dict[str, object],
) -> dict[str, object]:
    """Fit deployable reference M4 models on full dataset and write §9.8 artefact manifest."""
    gt_map = dict(
        zip(
            incidents_df["incident_id"].astype(str),
            incidents_df["ground_truth_root_cause_service_id"].astype(str),
            strict=True,
        )
    )
    event_map = dict(
        zip(
            incidents_df["incident_id"].astype(str),
            incidents_df["split_group_event"].astype(str),
            strict=True,
        )
    )
    feat_cols = [c for c in features_df.columns if c not in _NON_FEATURE_COLS]
    x_all = features_df[feat_cols].to_numpy(dtype="float64")
    y_all = np.asarray(
        [
            1 if str(s) == gt_map[str(i)] else 0
            for i, s in zip(
                features_df["incident_id"], features_df["candidate_service_id"], strict=True
            )
        ],
        dtype="int64",
    )
    g_all = np.asarray([event_map[str(i)] for i in features_df["incident_id"]])

    cfg.artifacts_dir.mkdir(parents=True, exist_ok=True)
    saved: dict[str, dict[str, object]] = {}
    specs = {
        "M4a_metrics_logreg": (
            "m4a_logreg.joblib",
            _make_lr_pipeline(cfg, class_weight="balanced").fit(x_all, y_all),
        ),
        "M4b_metrics_lightgbm": ("m4b_lightgbm.joblib", _make_lgbm_clf(cfg).fit(x_all, y_all)),
        "M4c_metrics_logreg_platt": (
            "m4c_logreg_platt.joblib",
            _fit_calibrated_lr(x_all, y_all, g_all, cfg),
        ),
    }
    for model_id, (fname, model_obj) in specs.items():
        path = cfg.artifacts_dir / fname
        joblib.dump({"model": model_obj, "feature_columns": feat_cols}, path)
        saved[model_id] = {
            "path": str(path),
            "sha256": sha256_file(path),
            "size_bytes": path.stat().st_size,
        }

    manifest: dict[str, object] = {
        "experiment_id": report["experiment_id"],
        "created_at_utc": report["generated_at_utc"],
        "git_commit": report["git_commit"],
        "dataset_name": report["dataset_name"],
        "manifest_id": report["manifest_id"],
        "hf_revision": report["hf_revision"],
        "split_hash_sha256": report["split_hash_sha256"],
        "feature_set_version": FEATURE_SET_VERSION,
        "feature_columns": feat_cols,
        "random_seed": cfg.random_seed,
        "env_lock_sha256": report["env_lock_sha256"],
        "hyperparameters": {
            "detector_params": cfg.detector_params.model_dump(),
            "supervised_params": cfg.supervised_params.model_dump(),
        },
        "train_incident_ids": sorted(incidents_df["incident_id"].astype(str).tolist()),
        "models": saved,
        "note": (
            "Full-data reference fits for inference plumbing only; reported metrics come "
            "strictly from out-of-fold grouped CV in results.json."
        ),
        "known_limitations": [
            "RE1-OB is metric-only (no logs, no traces, no dependency topology).",
            "Single-system Online Boutique benchmark; cross-system generalisation NOT_MEASURED.",
            (
                "re1ob_productcatalogservice_cpu_3 contains 63s stale Sock Shop "
                "residue and missing load/error."
            ),
            "re1ob_cartservice_disk_3 contains ephemeral frontend-check_mem (300 rows).",
        ],
    }
    manifest_path = cfg.artifacts_dir / "artifact_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"manifest_path": str(manifest_path), "sha256": sha256_file(manifest_path)}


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

    dq_path = Path("data/interim") / dataset_name / "data_quality_report.json"
    warning_case_ids: set[str] = set()
    if dq_path.exists():
        dq_data = json.loads(dq_path.read_text(encoding="utf-8"))
        warning_case_ids = {str(x) for x in dq_data["summary"].get("warning_case_ids", [])}

    inc_meta: dict[str, dict[str, str]] = {}
    warning_inc_ids: set[str] = set()
    valid_inc_ids: set[str] = set()
    unsupervised_scores: dict[str, dict[str, dict[str, float]]] = {}
    feat_frames: list[pd.DataFrame] = []
    rc_delays: list[float] = []
    rc_missed_delay = 0
    total_norm_fp = 0.0
    total_norm_pts = 0.0
    total_fault_tp = 0.0
    total_fault_pts = 0.0

    records = incidents_df.to_dict(orient="records")
    total_cases = len(records)
    for idx, row in enumerate(records, start=1):
        inc_id = str(row["incident_id"])
        case_id = str(row["source_case_id"])
        gt = str(row["ground_truth_root_cause_service_id"])
        fault = str(row["fault_type"])
        inc_meta[inc_id] = {"gt": gt, "fault": fault}
        if case_id in warning_case_ids:
            warning_inc_ids.add(inc_id)
        else:
            valid_inc_ids.add(inc_id)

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

        if idx % 25 == 0 or idx == total_cases:
            mem = _process_memory_mib()
            logger.info(
                "evaluation_progress",
                completed=idx,
                total=total_cases,
                elapsed_s=round(time.perf_counter() - t0, 1),
                rss_mib=mem["rss_mib"],
            )

    features_df = pd.concat(feat_frames, ignore_index=True)
    infra_prefixes = {p.strip().lower() for p in cfg.infra_noise_prefixes}

    results_all_entities: dict[str, object] = {}
    results_infra_filtered: dict[str, object] = {}
    results_valid_only: dict[str, object] = {}
    results_warning_only: dict[str, object] = {}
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
        if warning_inc_ids:
            ov_val, _ = _evaluate_score_dict(
                sc_map,
                inc_meta,
                exclude_prefixes=set(),
                bootstrap_samples=cfg.bootstrap_samples,
                seed=cfg.random_seed,
                include_ids=valid_inc_ids,
            )
            ov_warn, _ = _evaluate_score_dict(
                sc_map,
                inc_meta,
                exclude_prefixes=set(),
                bootstrap_samples=cfg.bootstrap_samples,
                seed=cfg.random_seed,
                include_ids=warning_inc_ids,
            )
            results_valid_only[model_id] = ov_val
            results_warning_only[model_id] = ov_warn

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
                "M4a/M4b use class_weight='balanced' and MUST NOT be treated as calibrated "
                "probabilities; M4c uses unweighted LogisticRegression with train-fold GroupKFold "
                "sigmoid (Platt) calibration."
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
    mem_end = _process_memory_mib()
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
            "process_rss_mib_end": mem_end["rss_mib"],
            "process_peak_rss_mib": mem_end["peak_rss_mib"],
        },
        "runtime_seconds": elapsed_s,
        "incident_count": len(incidents_df),
        "valid_status_case_count": len(valid_inc_ids),
        "warning_status_case_count": len(warning_inc_ids),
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
        "unsupervised_valid_only_diagnostic": results_valid_only,
        "unsupervised_warning_only_diagnostic": results_warning_only,
        "unsupervised_per_fault_all_entities": per_fault_all,
        "supervised_cv": supervised_by_scheme,
        "excluded_infra_prefixes_diagnostic_only": sorted(infra_prefixes),
    }

    report["model_artifacts"] = _persist_model_artifacts(features_df, incidents_df, cfg, report)
    out_json = cfg.output_dir / "results.json"
    out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    logger.info("evaluation_complete", output=str(out_json), elapsed_s=elapsed_s)
    return report
