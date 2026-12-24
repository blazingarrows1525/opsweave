"""Leakage-free M2 log template mining (in-memory Drain3 or masked-template) and features.

Drain3 state is kept strictly in memory (``persistence_handler=None`` — never deserialises
untrusted ``jsonpickle`` payloads) and fitted exclusively on ``timestamp < inject_time``.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
import pandas as pd
from drain3 import TemplateMiner
from drain3.template_miner_config import TemplateMinerConfig

from opsweave.common.redaction import (
    detect_prompt_injection_signals,
    normalise_log_for_mining,
    redact_sensitive_text,
)
from opsweave.common.silence import compute_silence_arrays
from opsweave.ingestion.rcaeval.aliases import resolve_canonical_service_id
from opsweave.schemas.multimodal import LogTemplate

LOG_FEATURE_VERSION = "logs_v1.3.0"
MIN_JSD_WINDOW_COUNT = 10

_ERROR_KEYWORD_RE = re.compile(
    r"(?i)\b(error|err|exception|fail|failed|failure|timeout|timed out|"
    r"deadline|exceeded|unavailable|refused|reset|panic|fatal|oom|killed|warn|warning|5\d\d)\b"
)


@dataclass(frozen=True)
class CaseLogResult:
    """Unified M2 log analysis output consumed by multimodal_runner and tests."""

    incident_id: str
    parser_name: str
    total_lines: int
    prompt_injection_hits: int
    redaction_count: int
    templates: list[LogTemplate]
    service_features: pd.DataFrame
    scores_by_detector: dict[str, dict[str, float]]
    evidence_refs_by_service: dict[str, list[str]]


def _new_template_miner() -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.drain_depth = 4
    cfg.drain_sim_th = 0.5
    cfg.drain_max_children = 100
    cfg.drain_max_clusters = 2000
    cfg.profiling_enabled = False
    return TemplateMiner(persistence_handler=None, config=cfg)


def _jensen_shannon_divergence(norm_c: Counter[str], fault_c: Counter[str]) -> float:
    """Compute bounded Jensen-Shannon divergence in [0, 1] (base-2 log)."""
    n_tot = sum(norm_c.values())
    f_tot = sum(fault_c.values())
    if n_tot == 0 and f_tot == 0:
        return 0.0
    if n_tot == 0 or f_tot == 0:
        return 1.0
    keys = set(norm_c.keys()) | set(fault_c.keys())
    jsd = 0.0
    for k in keys:
        p = norm_c.get(k, 0) / n_tot
        q = fault_c.get(k, 0) / f_tot
        m = 0.5 * (p + q)
        if p > 0.0:
            jsd += 0.5 * p * math.log2(p / m)
        if q > 0.0:
            jsd += 0.5 * q * math.log2(q / m)
    return float(min(1.0, max(0.0, jsd)))


def _shannon_entropy(counts: Counter[str]) -> float:
    total = sum(counts.values())
    if total <= 0:
        return 0.0
    return float(-sum((c / total) * math.log2(c / total) for c in counts.values() if c > 0))


def analyze_case_logs(
    logs_df: pd.DataFrame,
    *,
    incident_id: str,
    system_id: str,
    inject_time_s: int,
    source_case_id: str | None = None,
    all_candidate_service_ids: list[str] | None = None,
    use_drain3: bool = True,
    min_jsd_window_count: int = MIN_JSD_WINDOW_COUNT,
) -> CaseLogResult:
    """Redact, template-mine (normal window only), and score per-service log anomalies."""
    required = {"timestamp", "container_name", "message"}
    missing = required - set(logs_df.columns)
    if missing:
        msg = f"Missing required log columns: {sorted(missing)}"
        raise ValueError(msg)

    parser_name = "drain3" if use_drain3 else "masked_template"
    cands_seed = set(all_candidate_service_ids or [])
    case_ref = source_case_id or incident_id.split(":", 1)[-1]

    if logs_df.empty:
        empty_rows = [
            {
                "incident_id": incident_id,
                "candidate_service_id": svc,
                "has_logs": 0.0,
                "log_norm_count": 0.0,
                "log_fault_count": 0.0,
                "log_vol_log_ratio": 0.0,
                "log_err_norm_rate": 0.0,
                "log_err_fault_rate": 0.0,
                "log_err_rate_delta": 0.0,
                "log_unseen_template_ratio": 0.0,
                "log_unique_unseen_templates": 0.0,
                "log_template_jsd": 0.0,
                "log_entropy_delta": 0.0,
                "log_peer_drop_frac": 0.0,
                "log_excess_drop_log": 0.0,
                "log_drop_z": 0.0,
            }
            for svc in sorted(cands_seed)
        ]
        return CaseLogResult(
            incident_id=incident_id,
            parser_name=parser_name,
            total_lines=0,
            prompt_injection_hits=0,
            redaction_count=0,
            templates=[],
            service_features=pd.DataFrame(empty_rows),
            scores_by_detector={"M2a_log_error_burst": {}, "M2b_log_template_jsd": {}},
            evidence_refs_by_service={},
        )

    ts_arr = logs_df["timestamp"].to_numpy(dtype="int64")
    is_norm = ts_arr < inject_time_s
    norm_dur_s = (
        max(1.0, float(inject_time_s - int(ts_arr[is_norm].min()))) if np.any(is_norm) else 1.0
    )
    fault_dur_s = (
        max(1.0, float(int(ts_arr[~is_norm].max()) - inject_time_s + 1))
        if np.any(~is_norm)
        else 1.0
    )

    miner = _new_template_miner() if use_drain3 else None
    raw_containers = logs_df["container_name"].fillna("unknown").astype(str).tolist()
    raw_messages = logs_df["message"].fillna("").astype(str).tolist()

    svc_cache: dict[str, str] = {}
    prep_cache: dict[str, tuple[str, str, int, int, bool]] = {}
    masked_to_tpl: dict[str, tuple[str, str]] = {}
    tpl_norm_counts: Counter[str] = Counter()
    tpl_fault_counts: Counter[str] = Counter()
    tpl_text: dict[str, str] = {}
    tpl_services: dict[str, set[str]] = {}

    svc_norm_tpl: dict[str, Counter[str]] = {}
    svc_fault_tpl: dict[str, Counter[str]] = {}
    svc_norm_cnt: Counter[str] = Counter()
    svc_fault_cnt: Counter[str] = Counter()
    svc_norm_err: Counter[str] = Counter()
    svc_fault_err: Counter[str] = Counter()
    svc_err_snips: dict[str, Counter[str]] = {}
    svc_novel_snips: dict[str, Counter[str]] = {}

    redaction_total = 0
    prompt_inj_total = 0

    def _map_svc(raw: str) -> str:
        cached = svc_cache.get(raw)
        if cached is not None:
            return cached
        cid = resolve_canonical_service_id(system_id, raw)
        svc_cache[raw] = cid
        return cid

    def _prep(msg: str) -> tuple[str, str, int, int, bool]:
        cached = prep_cache.get(msg)
        if cached is not None:
            return cached
        redacted, tags = redact_sensitive_text(msg)
        masked = normalise_log_for_mining(msg)
        inj_hits = len(detect_prompt_injection_signals(msg))
        has_err = bool(_ERROR_KEYWORD_RE.search(redacted))
        val = (redacted, masked, len(tags), inj_hits, has_err)
        prep_cache[msg] = val
        return val

    norm_indices = np.flatnonzero(is_norm).tolist()
    fault_indices = np.flatnonzero(~is_norm).tolist()

    # Pass 1: fit templates exclusively on normal window
    for idx in norm_indices:
        svc = _map_svc(raw_containers[idx])
        _, masked, r_cnt, inj_cnt, has_err = _prep(raw_messages[idx])
        redaction_total += r_cnt
        prompt_inj_total += inj_cnt
        cached_tpl = masked_to_tpl.get(masked)
        if cached_tpl is None:
            if miner is not None:
                res = miner.add_log_message(masked)
                tid = f"d3:{int(res['cluster_id'])}"
                t_text = str(res["template_mined"])
            else:
                tid = f"mt:{len(masked_to_tpl) + 1}"
                t_text = masked
            cached_tpl = (tid, t_text)
            masked_to_tpl[masked] = cached_tpl
            tpl_text[tid] = t_text
        tid = cached_tpl[0]
        tpl_norm_counts[tid] += 1
        tpl_services.setdefault(tid, set()).add(svc)
        svc_norm_tpl.setdefault(svc, Counter())[tid] += 1
        svc_norm_cnt[svc] += 1
        if has_err:
            svc_norm_err[svc] += 1

    normal_tids = set(tpl_text.keys())
    fault_match_cache: dict[str, tuple[str, str]] = {}
    novel_counter = 0

    # Pass 2: match faulty window against normal-fitted clusters (never update clusters)
    for idx in fault_indices:
        svc = _map_svc(raw_containers[idx])
        redacted, masked, r_cnt, inj_cnt, has_err = _prep(raw_messages[idx])
        redaction_total += r_cnt
        prompt_inj_total += inj_cnt
        if masked in masked_to_tpl:
            tid, t_text = masked_to_tpl[masked]
        elif masked in fault_match_cache:
            tid, t_text = fault_match_cache[masked]
        else:
            if miner is not None:
                cl = miner.match(masked)
                if cl is not None:
                    tid = f"d3:{int(cl.cluster_id)}"
                    t_text = tpl_text.get(tid, masked)
                else:
                    novel_counter += 1
                    tid = f"novel:{novel_counter}"
                    t_text = masked
            else:
                novel_counter += 1
                tid = f"novel:{novel_counter}"
                t_text = masked
            fault_match_cache[masked] = (tid, t_text)
            tpl_text.setdefault(tid, t_text)

        tpl_fault_counts[tid] += 1
        tpl_services.setdefault(tid, set()).add(svc)
        svc_fault_tpl.setdefault(svc, Counter())[tid] += 1
        svc_fault_cnt[svc] += 1
        if has_err:
            svc_fault_err[svc] += 1
            svc_err_snips.setdefault(svc, Counter())[redacted[:140]] += 1
        if tid not in normal_tids:
            svc_novel_snips.setdefault(svc, Counter())[t_text[:140]] += 1

    all_svcs = sorted(cands_seed | set(svc_norm_cnt.keys()) | set(svc_fault_cnt.keys()))
    rows: list[dict[str, float | str]] = []
    err_scores: dict[str, float] = {}
    jsd_scores: dict[str, float] = {}
    evidence_refs: dict[str, list[str]] = {}

    for svc in all_svcs:
        nc = svc_norm_cnt[svc]
        fc = svc_fault_cnt[svc]
        has_logs = 1.0 if (nc + fc) > 0 else 0.0
        n_rate = nc / norm_dur_s
        f_rate = fc / fault_dur_s
        vol_lr = float(math.log1p(f_rate) - math.log1p(n_rate)) if has_logs else 0.0
        ne_rate = svc_norm_err[svc] / norm_dur_s
        fe_rate = svc_fault_err[svc] / fault_dur_s
        err_delta = fe_rate - ne_rate

        nt = svc_norm_tpl.get(svc, Counter())
        ft = svc_fault_tpl.get(svc, Counter())
        unseen_rows = sum(v for k, v in ft.items() if k not in nt)
        unseen_ratio = float(unseen_rows / fc) if fc > 0 else 0.0
        unique_unseen = float(sum(1 for k in ft if k not in nt))
        jsd_ok = has_logs > 0 and nc >= min_jsd_window_count and fc >= min_jsd_window_count
        jsd = _jensen_shannon_divergence(nt, ft) if jsd_ok else 0.0
        ent_delta = (_shannon_entropy(ft) - _shannon_entropy(nt)) if has_logs else 0.0

        err_scores[svc] = float(max(0.0, err_delta) * 10.0)
        jsd_scores[svc] = float(jsd)
        refs = [
            f"{case_ref}/logs.parquet#svc={svc}|err_cnt={cnt}|msg={snip}"
            for snip, cnt in svc_err_snips.get(svc, Counter()).most_common(2)
        ] + [
            f"{case_ref}/logs.parquet#svc={svc}|novel_cnt={cnt}|tpl={snip}"
            for snip, cnt in svc_novel_snips.get(svc, Counter()).most_common(2)
        ]
        evidence_refs[svc] = refs[:3]

        rows.append(
            {
                "incident_id": incident_id,
                "candidate_service_id": svc,
                "has_logs": has_logs,
                "log_norm_count": float(nc),
                "log_fault_count": float(fc),
                "log_vol_log_ratio": vol_lr,
                "log_err_norm_rate": float(ne_rate),
                "log_err_fault_rate": float(fe_rate),
                "log_err_rate_delta": float(err_delta),
                "log_unseen_template_ratio": unseen_ratio,
                "log_unique_unseen_templates": unique_unseen,
                "log_template_jsd": jsd,
                "log_entropy_delta": ent_delta,
            }
        )

    templates = [
        LogTemplate(
            template_id=tid,
            template_text=tpl_text[tid],
            parser_name=parser_name,
            parser_version="0.9.11" if use_drain3 else "1.0.0",
            normal_count=int(tpl_norm_counts.get(tid, 0)),
            faulty_count=int(tpl_fault_counts.get(tid, 0)),
            service_ids=sorted(tpl_services.get(tid, set())),
        )
        for tid in sorted(tpl_text.keys())
    ]

    return CaseLogResult(
        incident_id=incident_id,
        parser_name=parser_name,
        total_lines=len(logs_df),
        prompt_injection_hits=prompt_inj_total,
        redaction_count=redaction_total,
        templates=templates,
        service_features=_attach_log_silence(pd.DataFrame(rows)),
        scores_by_detector={
            "M2a_log_error_burst": err_scores,
            "M2b_log_template_jsd": jsd_scores,
        },
        evidence_refs_by_service=evidence_refs,
    )


def _attach_log_silence(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    p_drop, e_drop, z_drop = compute_silence_arrays(
        df["log_norm_count"].to_numpy(dtype="float64"),
        df["log_fault_count"].to_numpy(dtype="float64"),
    )
    out = df.copy()
    out["log_peer_drop_frac"] = p_drop
    out["log_excess_drop_log"] = e_drop
    out["log_drop_z"] = z_drop
    return out
