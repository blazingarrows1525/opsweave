"""Leakage-free M3 distributed trace analyzer and observed edge extractor.

Keys spans by ``(traceID, spanID)`` to prevent cross-trace collisions. Treats null
``statusCode`` as unset (NOT error) per ADR-0006. Uses ``resolve_canonical_service_id``
for verified alias alignment (e.g. ``frontendservice`` -> ``frontend`` in RE2-OB).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from opsweave.common.silence import compute_silence_arrays
from opsweave.ingestion.rcaeval.aliases import resolve_canonical_service_id
from opsweave.schemas.multimodal import TraceEdgeSummary

TRACE_FEATURE_VERSION = "traces_v1.2.0"


@dataclass(frozen=True)
class CaseTraceResult:
    """Unified M3 trace analysis output consumed by multimodal_runner and tests."""

    incident_id: str
    total_spans: int
    null_status_spans: int
    missing_parent_span_count: int
    observed_edges: list[TraceEdgeSummary]
    service_features: pd.DataFrame
    scores_by_detector: dict[str, dict[str, float]]
    evidence_refs_by_service: dict[str, list[str]]


def analyze_case_traces(
    traces_df: pd.DataFrame,
    *,
    incident_id: str,
    system_id: str,
    inject_time_s: int,
    source_case_id: str,
    all_candidate_service_ids: list[str] | None = None,
) -> CaseTraceResult:
    """Analyse span self-duration, error propagation, and observed caller->callee edges."""
    required = {
        "traceID",
        "spanID",
        "serviceName",
        "parentSpanID",
        "startTime",
        "duration",
        "statusCode",
    }
    missing = required - set(traces_df.columns)
    if missing:
        msg = f"Missing required trace columns: {sorted(missing)}"
        raise ValueError(msg)

    cands_seed = set(all_candidate_service_ids or [])
    if traces_df.empty:
        empty_rows = [
            {
                "incident_id": incident_id,
                "candidate_service_id": svc,
                "has_traces": 0.0,
                "trace_norm_spans": 0.0,
                "trace_fault_spans": 0.0,
                "trace_p95_log_ratio": 0.0,
                "trace_self_p95_log_ratio": 0.0,
                "trace_self_rz_peak": 0.0,
                "trace_error_rate_norm": 0.0,
                "trace_error_rate_faulty": 0.0,
                "trace_error_rate_delta": 0.0,
                "trace_leaf_error_ratio": 0.0,
                "trace_slowest_span_share": 0.0,
                "trace_peer_drop_frac": 0.0,
                "trace_excess_drop_log": 0.0,
                "trace_drop_z": 0.0,
            }
            for svc in sorted(cands_seed)
        ]
        return CaseTraceResult(
            incident_id=incident_id,
            total_spans=0,
            null_status_spans=0,
            missing_parent_span_count=0,
            observed_edges=[],
            service_features=pd.DataFrame(empty_rows),
            scores_by_detector={"M3a_trace_self_p95": {}, "M3b_trace_leaf_error": {}},
            evidence_refs_by_service={},
        )

    start_arr = traces_df["startTime"].to_numpy(dtype="int64")
    sample_ts = int(start_arr[0])
    if sample_ts > 10**17:
        scale_to_s = 1e-9
        inject_native = inject_time_s * 1_000_000_000
    elif sample_ts > 10**14:
        scale_to_s = 1e-6
        inject_native = inject_time_s * 1_000_000
    elif sample_ts > 10**11:
        scale_to_s = 1e-3
        inject_native = inject_time_s * 1_000
    else:
        scale_to_s = 1.0
        inject_native = inject_time_s

    win_start_utc = datetime.fromtimestamp(float(start_arr.min()) * scale_to_s, tz=UTC)
    win_end_utc = datetime.fromtimestamp(float(start_arr.max()) * scale_to_s, tz=UTC)
    is_norm = start_arr < inject_native

    dur_arr = pd.to_numeric(traces_df["duration"], errors="coerce").fillna(0.0).to_numpy("float64")
    status_num = pd.to_numeric(traces_df["statusCode"], errors="coerce")
    null_status_count = int(status_num.isna().sum())
    # Null statusCode represents unset HTTP edge spans (ADR-0006), NOT errors
    is_err = (status_num.notna() & (status_num != 0)).to_numpy(dtype=bool)

    trace_ids = traces_df["traceID"].astype(str).tolist()
    span_ids = traces_df["spanID"].astype(str).tolist()
    raw_parents = traces_df["parentSpanID"].fillna("").astype(str).tolist()
    raw_svcs = traces_df["serviceName"].astype(str).tolist()

    svc_cache: dict[str, str] = {}

    def _norm_svc(raw: str) -> str:
        cached = svc_cache.get(raw)
        if cached is not None:
            return cached
        res = resolve_canonical_service_id(system_id, raw)
        svc_cache[raw] = res
        return res

    norm_svcs = [_norm_svc(s) for s in raw_svcs]
    span_to_svc: dict[tuple[str, str], str] = {}
    for tid, sid, svc in zip(trace_ids, span_ids, norm_svcs, strict=True):
        span_to_svc[(tid, sid)] = svc

    children_dur_sum: dict[tuple[str, str], float] = defaultdict(float)
    children_has_err: dict[tuple[str, str], bool] = defaultdict(bool)
    edge_norm_durs: dict[tuple[str, str], list[float]] = defaultdict(list)
    edge_fault_durs: dict[tuple[str, str], list[float]] = defaultdict(list)
    edge_norm_err: Counter[tuple[str, str]] = Counter()
    edge_fault_err: Counter[tuple[str, str]] = Counter()
    trace_fault_slowest_dur: dict[str, float] = {}
    trace_fault_slowest_svc: dict[str, str] = {}
    missing_parent_count = 0

    for tid, psid, svc, d, e, norm_flag in zip(
        trace_ids,
        raw_parents,
        norm_svcs,
        dur_arr.tolist(),
        is_err.tolist(),
        is_norm.tolist(),
        strict=True,
    ):
        if psid and psid != "None":
            pkey = (tid, psid)
            parent_svc = span_to_svc.get(pkey)
            if parent_svc is None:
                missing_parent_count += 1
            else:
                children_dur_sum[pkey] += d
                if e:
                    children_has_err[pkey] = True
                if parent_svc != svc:
                    ek = (parent_svc, svc)
                    if norm_flag:
                        edge_norm_durs[ek].append(d)
                        if e:
                            edge_norm_err[ek] += 1
                    else:
                        edge_fault_durs[ek].append(d)
                        if e:
                            edge_fault_err[ek] += 1
        if not norm_flag and d > trace_fault_slowest_dur.get(tid, -1.0):
            trace_fault_slowest_dur[tid] = d
            trace_fault_slowest_svc[tid] = svc

    svc_norm_dur: dict[str, list[float]] = defaultdict(list)
    svc_fault_dur: dict[str, list[float]] = defaultdict(list)
    svc_norm_self: dict[str, list[float]] = defaultdict(list)
    svc_fault_self: dict[str, list[float]] = defaultdict(list)
    svc_norm_err: Counter[str] = Counter()
    svc_fault_err: Counter[str] = Counter()
    svc_leaf_err: Counter[str] = Counter()
    svc_norm_cnt: Counter[str] = Counter()
    svc_fault_cnt: Counter[str] = Counter()
    slowest_hits: Counter[str] = Counter(trace_fault_slowest_svc.values())
    total_fault_traces = max(1, len(trace_fault_slowest_svc))

    for tid, sid, svc, d, e, norm_flag in zip(
        trace_ids,
        span_ids,
        norm_svcs,
        dur_arr.tolist(),
        is_err.tolist(),
        is_norm.tolist(),
        strict=True,
    ):
        self_d = max(0.0, d - children_dur_sum.get((tid, sid), 0.0))
        if norm_flag:
            svc_norm_cnt[svc] += 1
            svc_norm_dur[svc].append(d)
            svc_norm_self[svc].append(self_d)
            if e:
                svc_norm_err[svc] += 1
        else:
            svc_fault_cnt[svc] += 1
            svc_fault_dur[svc].append(d)
            svc_fault_self[svc].append(self_d)
            if e:
                svc_fault_err[svc] += 1
                if not children_has_err.get((tid, sid), False):
                    svc_leaf_err[svc] += 1

    all_svcs = sorted(cands_seed | set(svc_norm_cnt.keys()) | set(svc_fault_cnt.keys()))
    rows: list[dict[str, float | str]] = []
    self_p95_scores: dict[str, float] = {}
    leaf_err_scores: dict[str, float] = {}
    evidence_refs: dict[str, list[str]] = {}

    for svc in all_svcs:
        nc = svc_norm_cnt[svc]
        fc = svc_fault_cnt[svc]
        has_tr = 1.0 if (nc + fc) > 0 else 0.0
        if has_tr:
            nd = np.asarray(svc_norm_dur[svc], dtype="float64") if nc else np.array([0.0])
            fd = np.asarray(svc_fault_dur[svc], dtype="float64") if fc else np.array([0.0])
            ns = np.asarray(svc_norm_self[svc], dtype="float64") if nc else np.array([0.0])
            fs = np.asarray(svc_fault_self[svc], dtype="float64") if fc else np.array([0.0])

            n_p95 = float(np.quantile(nd, 0.95))
            f_p95 = float(np.quantile(fd, 0.95))
            ns_med = float(np.median(ns))
            ns_mad = float(np.median(np.abs(ns - ns_med)))
            ns_scale = max(1.4826 * ns_mad, float(np.std(ns)), 1.0)
            ns_p95 = float(np.quantile(ns, 0.95))
            fs_p95 = float(np.quantile(fs, 0.95))

            p95_lr = float(np.log1p(f_p95) - np.log1p(n_p95))
            self_p95_lr = float(np.log1p(fs_p95) - np.log1p(ns_p95))
            self_rz_peak = float(np.clip((float(np.max(fs)) - ns_med) / ns_scale, 0.0, 1.0e4))
            n_er = float(svc_norm_err[svc] / max(1, nc))
            f_er = float(svc_fault_err[svc] / max(1, fc))
            leaf_er = float(svc_leaf_err[svc] / max(1, fc))
            slow_share = float(slowest_hits[svc] / total_fault_traces)
        else:
            p95_lr = self_p95_lr = self_rz_peak = n_er = f_er = leaf_er = slow_share = 0.0

        self_p95_scores[svc] = self_p95_lr
        leaf_err_scores[svc] = leaf_er
        evidence_refs[svc] = (
            [
                f"{source_case_id}/traces.parquet#svc={svc}|self_p95_lr={self_p95_lr:.3f}|self_rz={self_rz_peak:.2f}",
                f"{source_case_id}/traces.parquet#svc={svc}|leaf_err={svc_leaf_err[svc]}|err_f={f_er:.4f}",
            ]
            if has_tr
            else []
        )
        rows.append(
            {
                "incident_id": incident_id,
                "candidate_service_id": svc,
                "has_traces": has_tr,
                "trace_norm_spans": float(nc),
                "trace_fault_spans": float(fc),
                "trace_p95_log_ratio": p95_lr,
                "trace_self_p95_log_ratio": self_p95_lr,
                "trace_self_rz_peak": self_rz_peak,
                "trace_error_rate_norm": n_er,
                "trace_error_rate_faulty": f_er,
                "trace_error_rate_delta": f_er - n_er,
                "trace_leaf_error_ratio": leaf_er,
                "trace_slowest_span_share": slow_share,
            }
        )

    all_edge_keys = sorted(set(edge_norm_durs.keys()) | set(edge_fault_durs.keys()))
    edges: list[TraceEdgeSummary] = []
    for caller, callee in all_edge_keys:
        nd_list = edge_norm_durs.get((caller, callee), [])
        fd_list = edge_fault_durs.get((caller, callee), [])
        edges.append(
            TraceEdgeSummary(
                caller_service_id=caller,
                callee_service_id=callee,
                edge_semantics="observed_call",
                window_start_utc=win_start_utc,
                window_end_utc=win_end_utc,
                normal_call_count=len(nd_list),
                faulty_call_count=len(fd_list),
                normal_p95_duration_us=float(np.quantile(nd_list, 0.95)) if nd_list else None,
                faulty_p95_duration_us=float(np.quantile(fd_list, 0.95)) if fd_list else None,
                normal_error_count=int(edge_norm_err.get((caller, callee), 0)),
                faulty_error_count=int(edge_fault_err.get((caller, callee), 0)),
                source_ref=f"{source_case_id}/traces.parquet#edge={caller}->{callee}",
            )
        )

    return CaseTraceResult(
        incident_id=incident_id,
        total_spans=len(traces_df),
        null_status_spans=null_status_count,
        missing_parent_span_count=missing_parent_count,
        observed_edges=edges,
        service_features=_attach_trace_silence(pd.DataFrame(rows)),
        scores_by_detector={
            "M3a_trace_self_p95": self_p95_scores,
            "M3b_trace_leaf_error": leaf_err_scores,
        },
        evidence_refs_by_service=evidence_refs,
    )


def _attach_trace_silence(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    p_drop, e_drop, z_drop = compute_silence_arrays(
        df["trace_norm_spans"].to_numpy(dtype="float64"),
        df["trace_fault_spans"].to_numpy(dtype="float64"),
    )
    out = df.copy()
    out["trace_peer_drop_frac"] = p_drop
    out["trace_excess_drop_log"] = e_drop
    out["trace_drop_z"] = z_drop
    return out
