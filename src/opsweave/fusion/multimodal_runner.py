"""RE2-OB multimodal extraction and ablation runner (Experiments E0-E6, E11)."""

from __future__ import annotations

import gc
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss
from sklearn.model_selection import GroupKFold

from opsweave.common.logging import get_logger
from opsweave.common.security import ensure_within_directory, sha256_file
from opsweave.common.timestamps import detect_unix_time_unit
from opsweave.config.settings import DetectorParams, EvaluationConfig
from opsweave.evaluation.metrics import (
    aggregate_ranking_metrics,
    expected_calibration_error,
    ranking_metrics_for_case,
)
from opsweave.evaluation.runner import (
    _fit_calibrated_lr,
    _make_lgbm_clf,
    _make_lr_pipeline,
    _process_memory_mib,
)
from opsweave.evaluation.splits import assert_no_group_overlap
from opsweave.ingestion.rcaeval.validator import split_metric_column
from opsweave.logs.analyzer import LOG_FEATURE_VERSION, analyze_case_logs
from opsweave.metrics.detectors import FEATURE_SET_VERSION, analyze_case_metrics
from opsweave.preprocessing.rcaeval_metrics import _case_to_long_table
from opsweave.schemas.multimodal import TraceEdgeSummary
from opsweave.traces.analyzer import TRACE_FEATURE_VERSION, analyze_case_traces

logger = get_logger(__name__)
_META_COLS = {
    "incident_id",
    "candidate_service_id",
    "_label",
    "_fault",
    "_service_group",
    "_event_group",
}


def _topology_features_for_case(
    base_df: pd.DataFrame,
    edges: list[TraceEdgeSummary],
) -> pd.DataFrame:
    """Compute non-causal observed-call propagation features from trace edges."""
    cands = base_df["candidate_service_id"].astype(str).tolist()
    metric_cusum = dict(zip(base_df["candidate_service_id"], base_df["cusum_max"], strict=True))
    trace_self_rz = dict(
        zip(base_df["candidate_service_id"], base_df["trace_self_rz_peak"], strict=True)
    )
    log_jsd = dict(zip(base_df["candidate_service_id"], base_df["log_template_jsd"], strict=True))

    outgoing: dict[str, list[TraceEdgeSummary]] = {s: [] for s in cands}
    incoming: dict[str, list[TraceEdgeSummary]] = {s: [] for s in cands}
    for e in edges:
        if e.caller_service_id in outgoing:
            outgoing[e.caller_service_id].append(e)
        if e.callee_service_id in incoming:
            incoming[e.callee_service_id].append(e)

    rows: list[dict[str, float | str]] = []
    for svc in cands:
        outs = outgoing[svc]
        ins = incoming[svc]
        callees = [e.callee_service_id for e in outs]
        down_cusum_max = max((float(metric_cusum.get(c, 0.0)) for c in callees), default=0.0)
        down_self_max = max((float(trace_self_rz.get(c, 0.0)) for c in callees), default=0.0)
        down_log_max = max((float(log_jsd.get(c, 0.0)) for c in callees), default=0.0)
        edge_out_lr = max(
            (
                float(
                    np.log1p(e.faulty_p95_duration_us or 0.0)
                    - np.log1p(e.normal_p95_duration_us or 0.0)
                )
                for e in outs
            ),
            default=0.0,
        )
        edge_in_lr = max(
            (
                float(
                    np.log1p(e.faulty_p95_duration_us or 0.0)
                    - np.log1p(e.normal_p95_duration_us or 0.0)
                )
                for e in ins
            ),
            default=0.0,
        )
        edge_out_err = max(
            (
                float(e.faulty_error_count / max(e.faulty_call_count, 1))
                - float(e.normal_error_count / max(e.normal_call_count, 1))
                for e in outs
            ),
            default=0.0,
        )
        edge_in_err = max(
            (
                float(e.faulty_error_count / max(e.faulty_call_count, 1))
                - float(e.normal_error_count / max(e.normal_call_count, 1))
                for e in ins
            ),
            default=0.0,
        )
        rows.append(
            {
                "candidate_service_id": svc,
                "topo_in_degree": float(len(ins)),
                "topo_out_degree": float(len(outs)),
                "topo_down_cusum_max": down_cusum_max,
                "topo_down_self_rz_max": down_self_max,
                "topo_down_log_jsd_max": down_log_max,
                "topo_cusum_excess_over_down": float(metric_cusum.get(svc, 0.0)) - down_cusum_max,
                "topo_self_rz_excess_over_down": float(trace_self_rz.get(svc, 0.0)) - down_self_max,
                "topo_edge_out_p95_log_ratio": edge_out_lr,
                "topo_edge_in_p95_log_ratio": edge_in_lr,
                "topo_edge_in_minus_out_lr": edge_in_lr - edge_out_lr,
                "topo_edge_out_err_delta": edge_out_err,
                "topo_edge_in_err_delta": edge_in_err,
            }
        )
    return pd.DataFrame(rows)


def extract_re2ob_multimodal_features(
    *,
    raw_dir: Path,
    source_dataset: str,
    system_id: str,
    detector_params: DetectorParams,
    out_dir: Path,
    seed: int = 42,
    use_drain3: bool = True,
    max_cases: int | None = None,
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Stream RE2-OB cases sequentially (bounded RAM) into a multimodal candidate table."""
    t0 = time.perf_counter()
    idx_df = pd.read_parquet(ensure_within_directory(raw_dir, raw_dir / "cases.parquet"))
    case_dirs = sorted(
        p.name for p in raw_dir.iterdir() if p.is_dir() and p.name.startswith(("re2", "re3"))
    )
    subset = idx_df[(idx_df["dataset"] == source_dataset) & (idx_df["case"].isin(case_dirs))]
    subset = subset.sort_values("case")
    if max_cases is not None:
        subset = subset.head(max_cases)

    merged_frames: list[pd.DataFrame] = []
    all_edges: list[dict[str, object]] = []
    parsers_used: set[str] = set()
    total_prompt_inj = 0
    total_spans = 0
    total_logs = 0
    cases_with_logs = 0
    cases_with_traces = 0
    records = subset.to_dict(orient="records")

    for i, row in enumerate(records, start=1):
        case_id = str(row["case"])
        inc_id = f"{source_dataset}:{case_id}"
        rc_raw = str(row["root_cause_service"])
        fault_raw = str(row["fault"])
        gt_svc = f"{system_id}:{rc_raw.strip().lower()}"

        case_dir = ensure_within_directory(raw_dir, raw_dir / case_id)
        inject_raw = int((case_dir / "inject_time.txt").read_text(encoding="utf-8").strip())
        time_unit = detect_unix_time_unit(inject_raw)
        if time_unit != "unix_s":
            msg = f"Unexpected RE2 inject_time unit {time_unit} in {case_id}"
            raise ValueError(msg)

        # 1. Metrics
        m_wide = pd.read_parquet(case_dir / "metrics.parquet").sort_values("time")
        for col in m_wide.columns:
            if col != "time":
                split_metric_column(str(col))
        long_tbl, _ = _case_to_long_table(
            df=m_wide,
            incident_id=inc_id,
            source_case_id=case_id,
            system_id=system_id,
            inject_raw=inject_raw,
            time_unit=time_unit,
        )
        m_long = long_tbl.to_pandas()
        m_res = analyze_case_metrics(m_long, inc_id, detector_params, seed=seed)
        cands = list(m_res.candidate_ids)

        # 2. Logs (optional — e.g. absent in selected RE2-TT cases)
        logs_path = case_dir / "logs.parquet"
        if logs_path.exists():
            l_df = pd.read_parquet(logs_path)
            if not l_df.empty:
                cases_with_logs += 1
        else:
            l_df = pd.DataFrame(columns=["timestamp", "container_name", "message"])
        l_res = analyze_case_logs(
            l_df,
            incident_id=inc_id,
            system_id=system_id,
            inject_time_s=inject_raw,
            all_candidate_service_ids=cands,
            use_drain3=use_drain3,
        )
        parsers_used.add(l_res.parser_name)
        total_logs += l_res.total_lines
        total_prompt_inj += l_res.prompt_injection_hits

        # 3. Traces + Observed call edges (optional — absent in RE2-SS / RE3-SS)
        traces_path = case_dir / "traces.parquet"
        if traces_path.exists():
            t_df = pd.read_parquet(traces_path)
            if not t_df.empty:
                cases_with_traces += 1
        else:
            t_df = pd.DataFrame(
                columns=[
                    "traceID",
                    "spanID",
                    "serviceName",
                    "parentSpanID",
                    "startTime",
                    "duration",
                    "statusCode",
                ]
            )
        t_res = analyze_case_traces(
            t_df,
            incident_id=inc_id,
            system_id=system_id,
            inject_time_s=inject_raw,
            source_case_id=case_id,
            all_candidate_service_ids=cands,
        )
        total_spans += t_res.total_spans
        for e in t_res.observed_edges:
            all_edges.append({"incident_id": inc_id, **e.model_dump(mode="json")})

        # Align on unified candidate pool (never filtered by ground truth)
        merged = m_res.candidate_features.merge(
            l_res.service_features.drop(columns=["incident_id"]),
            on="candidate_service_id",
            how="outer",
        ).merge(
            t_res.service_features.drop(columns=["incident_id"]),
            on="candidate_service_id",
            how="outer",
        )
        merged["incident_id"] = inc_id
        merged["has_metrics"] = np.where(merged["n_metrics"].fillna(0.0) > 0, 1.0, 0.0)
        for col in merged.columns:
            if col not in ("incident_id", "candidate_service_id"):
                merged[col] = merged[col].fillna(0.0)

        topo = _topology_features_for_case(merged, t_res.observed_edges)
        merged = merged.merge(topo, on="candidate_service_id", how="left")
        merged["_label"] = (merged["candidate_service_id"] == gt_svc).astype("int64")
        merged["_fault"] = fault_raw
        merged["_service_group"] = f"{source_dataset}:{rc_raw.strip().lower()}"
        merged["_event_group"] = f"{source_dataset}:{rc_raw.strip().lower()}:{fault_raw}"
        merged_frames.append(merged)

        # Release case frames promptly on low-RAM laptop
        del m_wide, long_tbl, m_long, l_df, t_df, m_res, l_res, t_res
        gc.collect()

        if i % 5 == 0 or i == len(records):
            mem = _process_memory_mib()
            logger.info(
                "re2_extract_progress",
                completed=i,
                total=len(records),
                elapsed_s=round(time.perf_counter() - t0, 1),
                rss_mib=mem["rss_mib"],
            )

    full_df = pd.concat(merged_frames, ignore_index=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    feat_path = out_dir / "multimodal_features.parquet"
    edge_path = out_dir / "observed_edges.parquet"
    full_df.to_parquet(feat_path, index=False, compression="zstd")
    edges_out = (
        pd.DataFrame(all_edges)
        if all_edges
        else pd.DataFrame(
            columns=[
                "incident_id",
                "caller_service_id",
                "callee_service_id",
                "edge_semantics",
                "normal_call_count",
                "faulty_call_count",
                "source_ref",
            ]
        )
    )
    edges_out.to_parquet(edge_path, index=False, compression="zstd")
    meta: dict[str, object] = {
        "dataset_name": source_dataset,
        "system_id": system_id,
        "case_count": len(records),
        "cases_with_logs": cases_with_logs,
        "cases_with_traces": cases_with_traces,
        "candidate_row_count": len(full_df),
        "total_log_lines": total_logs,
        "total_trace_spans": total_spans,
        "observed_edge_rows": len(all_edges),
        "prompt_injection_hits_in_logs": total_prompt_inj,
        "log_parsers_used": sorted(parsers_used),
        "feature_versions": {
            "metrics": FEATURE_SET_VERSION,
            "logs": LOG_FEATURE_VERSION,
            "traces": TRACE_FEATURE_VERSION,
        },
        "features_sha256": sha256_file(feat_path),
        "edges_sha256": sha256_file(edge_path),
        "extract_seconds": round(time.perf_counter() - t0, 2),
        "extracted_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
    }
    return full_df, meta


def _feature_groups(columns: list[str]) -> dict[str, list[str]]:
    base = [c for c in columns if c not in _META_COLS]
    topo_cols = [c for c in base if c.startswith("topo_")]
    log_cols = [c for c in base if c.startswith("log_") or c == "has_logs"]
    trace_cols = [c for c in base if c.startswith("trace_") or c == "has_traces"]
    metric_cols = [c for c in base if c not in set(topo_cols) | set(log_cols) | set(trace_cols)]
    return {
        "E1_metrics_only": sorted(metric_cols),
        "E2_logs_only": sorted(log_cols),
        "E3_traces_only": sorted(trace_cols),
        "E4_metrics_logs": sorted(set(metric_cols) | set(log_cols)),
        "E5_metrics_logs_traces": sorted(set(metric_cols) | set(log_cols) | set(trace_cols)),
        "E6_all_plus_topology": sorted(
            set(metric_cols) | set(log_cols) | set(trace_cols) | set(topo_cols)
        ),
    }


def _eval_ablation_cv(
    df: pd.DataFrame,
    feat_cols: list[str],
    group_col: str,
    cfg: EvaluationConfig,
    *,
    zero_test_prefixes: tuple[str, ...] = (),
) -> dict[str, object]:
    inc_ids = df["incident_id"].drop_duplicates().sort_values().tolist()
    inc_grp = df[["incident_id", group_col]].drop_duplicates().sort_values("incident_id")[group_col]
    groups = inc_grp.astype(str).tolist()
    n_splits = min(cfg.cv_folds, len(set(groups)))
    gkf = GroupKFold(n_splits=n_splits)
    fold_map: dict[str, int] = {}
    for fi, (_, test_idx) in enumerate(gkf.split(inc_ids, groups=groups)):
        for idx in test_idx:
            fold_map[inc_ids[int(idx)]] = fi
    assert_no_group_overlap(inc_ids, groups, fold_map)

    folds = np.asarray([fold_map[str(i)] for i in df["incident_id"]])
    out_scores: dict[str, np.ndarray] = {
        "M4a_logreg": np.zeros(len(df), dtype="float64"),
        "M4b_lightgbm": np.zeros(len(df), dtype="float64"),
        "M4c_logreg_platt": np.zeros(len(df), dtype="float64"),
    }
    for fi in range(n_splits):
        tr = folds != fi
        te = folds == fi
        tr_df = df.iloc[tr]
        te_df = df.iloc[te].copy()
        if zero_test_prefixes:
            for col in feat_cols:
                drop_col = any(
                    col.startswith(p)
                    or (p == "log_" and col == "has_logs")
                    or (p == "trace_" and col == "has_traces")
                    for p in zero_test_prefixes
                )
                if drop_col:
                    te_df[col] = 0.0
        x_tr = tr_df[feat_cols].to_numpy(dtype="float64")
        y_tr = tr_df["_label"].to_numpy(dtype="int64")
        g_tr = tr_df["_event_group"].to_numpy()
        x_te = te_df[feat_cols].to_numpy(dtype="float64")
        out_scores["M4a_logreg"][te] = (
            _make_lr_pipeline(cfg, class_weight="balanced")
            .fit(x_tr, y_tr)
            .predict_proba(x_te)[:, 1]
        )
        out_scores["M4b_lightgbm"][te] = np.asarray(
            _make_lgbm_clf(cfg).fit(x_tr, y_tr).predict_proba(x_te), dtype="float64"
        )[:, 1]
        out_scores["M4c_logreg_platt"][te] = np.asarray(
            _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg).predict_proba(x_te), dtype="float64"
        )[:, 1]

    res: dict[str, object] = {}
    y_all = df["_label"].to_numpy(dtype="float64")
    base_rate = float(np.mean(y_all))
    b_const = base_rate * (1.0 - base_rate)
    for m_name, sc in out_scores.items():
        tmp = df[["incident_id", "candidate_service_id", "_label", "_fault"]].copy()
        tmp["_s"] = sc
        rows: list[dict[str, float]] = []
        by_fault: dict[str, list[dict[str, float]]] = {}
        for _, g in tmp.groupby("incident_id", sort=True):
            gt = str(g[g["_label"] == 1]["candidate_service_id"].iloc[0])
            flt = str(g["_fault"].iloc[0])
            sc_map = {
                str(s): float(v) for s, v in zip(g["candidate_service_id"], g["_s"], strict=True)
            }
            r = ranking_metrics_for_case(sc_map, gt)
            rows.append(r)
            by_fault.setdefault(flt, []).append(r)
        agg = aggregate_ranking_metrics(rows, bootstrap_samples=cfg.bootstrap_samples, seed=42)
        brier = float(brier_score_loss(y_all, np.clip(sc, 0.0, 1.0)))
        agg["brier_score"] = round(brier, 6)
        agg["brier_skill_vs_const"] = round(1.0 - brier / b_const, 4) if b_const > 0 else 0.0
        agg["ece_10bin"] = expected_calibration_error(y_all, np.clip(sc, 0.0, 1.0), n_bins=10)
        res[m_name] = {
            "overall": agg,
            "per_fault": {
                f: aggregate_ranking_metrics(fr, bootstrap_samples=cfg.bootstrap_samples, seed=42)
                for f, fr in sorted(by_fault.items())
            },
        }
    return res


def run_re2ob_ablations(
    full_df: pd.DataFrame,
    meta: dict[str, object],
    cfg: EvaluationConfig,
    out_dir: Path,
) -> dict[str, object]:
    """Run E0-E6 and E11 missing-modality ablations across grouped CV schemes."""
    groups = _feature_groups(list(full_df.columns))
    ablations: dict[str, object] = {}
    for scheme_name, g_col in (
        ("event_grouped", "_event_group"),
        ("leave_one_fault_out", "_fault"),
        ("leave_one_service_out", "_service_group"),
    ):
        scheme_res: dict[str, object] = {}
        for exp_key, cols in groups.items():
            scheme_res[exp_key] = _eval_ablation_cv(full_df, cols, g_col, cfg)
        # E11 missing-modality degradation evaluated on E6 full model
        scheme_res["E11_drop_traces_at_test"] = _eval_ablation_cv(
            full_df,
            groups["E6_all_plus_topology"],
            g_col,
            cfg,
            zero_test_prefixes=("trace_", "topo_"),
        )
        scheme_res["E11_drop_logs_at_test"] = _eval_ablation_cv(
            full_df,
            groups["E6_all_plus_topology"],
            g_col,
            cfg,
            zero_test_prefixes=("log_",),
        )
        ablations[scheme_name] = scheme_res

    report: dict[str, object] = {
        "experiment_id": cfg.experiment_id,
        "extraction_meta": meta,
        "feature_counts": {k: len(v) for k, v in groups.items()},
        "ablations": ablations,
        "peak_rss_mib": _process_memory_mib()["peak_rss_mib"],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "results.json"
    out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    logger.info("re2ob_ablation_complete", output=str(out_json))
    return report
