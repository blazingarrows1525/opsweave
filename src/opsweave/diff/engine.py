"""Evidence-gated before/after telemetry diff engine for deploys, canaries, and load tests."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from opsweave.common.security import sha256_bytes
from opsweave.common.silence import compute_silence_arrays, detect_hard_silent_service
from opsweave.connectors.snapshot import LogEvent, TelemetrySnapshot
from opsweave.metrics.detectors import exceedance_counts

MIN_BASELINE_SECONDS = 600.0
MIN_METRIC_POINTS = 4
MIN_LOG_SAMPLE_FOR_REGRESS = 15
MIN_TRACE_SAMPLE_FOR_REGRESS = 15
_MIN_JSD_DOCS = 30

# RE2 healthy-window calibrated thresholds (n=270, zero leakage from RE3/ORCA2/Nezha).
# Source: experiments/evaluation/m35_evidence_gate_calibration_v1/results.json
# Note: fractional log_err_rate_delta in [-1, 1] was NOT calibrated from parquet (err/s units).
BALANCED_EXCEEDANCE_THRESHOLD = 0.533333
BALANCED_JSD_THRESHOLD = 0.599186
BALANCED_TRACE_P95_RATIO_THRESHOLD = 2.346892
BALANCED_TRACE_ERR_DELTA_THRESHOLD = 0.05

STRICT_EXCEEDANCE_THRESHOLD = 0.4625
STRICT_JSD_THRESHOLD = 0.234113
STRICT_TRACE_P95_RATIO_THRESHOLD = 1.643122
STRICT_TRACE_ERR_DELTA_THRESHOLD = 0.05

_VAR_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f-]{27}\b|\b0x[0-9a-f]+\b|\b\d+(?:\.\d+)?\b",
    re.IGNORECASE,
)


def _log_template(msg: str) -> str:
    return _VAR_RE.sub("<*>", msg.strip().lower())[:120]


def _jsd_and_unseen(before_msgs: list[str], after_msgs: list[str]) -> tuple[float, float]:
    """Compute bounded Jensen-Shannon divergence [0, 1] and unseen template ratio."""
    if len(before_msgs) < _MIN_JSD_DOCS or len(after_msgs) < _MIN_JSD_DOCS:
        return 0.0, 0.0
    cb = Counter(_log_template(m) for m in before_msgs)
    ca = Counter(_log_template(m) for m in after_msgs)
    nb = float(sum(cb.values()))
    na = float(sum(ca.values()))
    vocab = set(cb) | set(ca)
    unseen = sum(cnt for tpl, cnt in ca.items() if tpl not in cb) / na
    jsd = 0.0
    for tpl in vocab:
        p = cb.get(tpl, 0) / nb
        q = ca.get(tpl, 0) / na
        m = 0.5 * (p + q)
        if p > 0.0:
            jsd += 0.5 * p * math.log2(p / m)
        if q > 0.0:
            jsd += 0.5 * q * math.log2(q / m)
    return float(max(0.0, min(1.0, jsd))), float(max(0.0, min(1.0, unseen)))


def _is_error_log(ev: LogEvent) -> bool:
    if ev.level in ("error", "fatal", "critical", "err"):
        return True
    low = ev.message.lower()
    return any(tok in low for tok in ("error", "timeout", "exception", "fail", "panic"))


def _cusum_ewma_split(base: np.ndarray, post: np.ndarray) -> tuple[float, float, float]:
    """Return (cusum_peak, ewma_peak, max_robust_z) for post vs base."""
    if base.size < 2 or post.size < 2:
        return 0.0, 0.0, 0.0
    med = float(np.median(base))
    mad = float(np.median(np.abs(base - med)))
    scale = max(1.4826 * mad, float(np.std(base)), 1e-6)
    z = (post - med) / scale
    pos_c = 0.0
    neg_c = 0.0
    max_c = 0.0
    ewma = 0.0
    max_e = 0.0
    for zi in z:
        zv = float(zi)
        pos_c = max(0.0, pos_c + zv - 0.5)
        neg_c = max(0.0, neg_c - zv - 0.5)
        max_c = max(max_c, pos_c, neg_c)
        ewma = 0.25 * zv + 0.75 * ewma
        max_e = max(max_e, abs(ewma))
    return float(max_c), float(max_e), float(np.max(np.abs(z)))


class MetricDelta(BaseModel):
    """Exact before/after numbers for one service metric."""

    service: str
    metric: str
    before_median: float
    after_median: float
    ratio: float | None = None
    delta: float
    exceedance_rate: float
    cusum_peak: float
    ewma_peak: float
    max_robust_z: float
    before_points: int
    after_points: int


class ServiceDiffFacts(BaseModel):
    """Per-service combined before/after telemetry facts and silence metrics."""

    service: str
    score: float = 0.0
    regressed: bool = False
    reasons: list[str] = Field(default_factory=list)
    metric_cusum_max: float = 0.0
    metric_ewma_max: float = 0.0
    metric_exceedance_rate: float = 0.0
    metric_max_robust_z: float = 0.0
    log_before_count: int = 0
    log_after_count: int = 0
    log_err_before: float = 0.0
    log_err_after: float = 0.0
    log_err_delta: float = 0.0
    log_template_jsd: float = 0.0
    log_unseen_ratio: float = 0.0
    log_peer_drop_frac: float = 0.0
    log_drop_z: float = 0.0
    trace_before_count: int = 0
    trace_after_count: int = 0
    trace_p50_before_ms: float | None = None
    trace_p50_after_ms: float | None = None
    trace_p95_before_ms: float | None = None
    trace_p95_after_ms: float | None = None
    trace_p95_ratio: float | None = None
    trace_err_before: float = 0.0
    trace_err_after: float = 0.0
    trace_err_delta: float = 0.0
    trace_peer_drop_frac: float = 0.0
    trace_drop_z: float = 0.0
    hard_silent: bool = False
    metrics: list[MetricDelta] = Field(default_factory=list)


class DiffEvidence(BaseModel):
    """Immutable hashed evidence record for one diff observation."""

    evidence_id: str
    service: str
    modality: Literal["metrics", "logs", "traces", "silence"]
    summary: str
    sha256: str


class DiffReport(BaseModel):
    """Verdict returned by ``opsweave diff`` (strictly non-causal)."""

    system_id: str
    verdict: Literal["PASS", "REGRESS", "WAIT"]
    exit_code: int
    verdict_reasons: list[str] = Field(default_factory=list)
    modalities_present: list[str] = Field(default_factory=list)
    baseline_duration_s: float | None = None
    after_duration_s: float | None = None
    top_service: str | None = None
    hard_silent_service: str | None = None
    disagreements: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    services: list[ServiceDiffFacts] = Field(default_factory=list)
    evidence: list[DiffEvidence] = Field(default_factory=list)
    source_refs: list[str] = Field(default_factory=list)
    is_causal: Literal[False] = False
    disclaimer: str = "Correlation is not causal certainty."


def _window_span_s(snap: TelemetrySnapshot) -> float | None:
    ts: list[float] = []
    for pts in snap.metrics.values():
        if pts:
            ts.append(pts[0][0])
            ts.append(pts[-1][0])
    if snap.logs:
        ts.append(snap.logs[0].time_s)
        ts.append(snap.logs[-1].time_s)
    if snap.spans:
        ts.append(snap.spans[0].time_s)
        ts.append(snap.spans[-1].time_s)
    if len(ts) < 2:
        return None
    return max(0.0, max(ts) - min(ts))


def _ev(
    service: str, modality: Literal["metrics", "logs", "traces", "silence"], summary: str
) -> DiffEvidence:
    raw = f"{modality}|{service}|{summary}".encode()
    digest = sha256_bytes(raw)
    return DiffEvidence(
        evidence_id=f"ev-{modality[:3]}-{digest[:10]}",
        service=service,
        modality=modality,
        summary=summary,
        sha256=digest,
    )


def compare_snapshots(
    before: TelemetrySnapshot,
    after: TelemetrySnapshot,
    *,
    mode: Literal["balanced", "strict"] = "balanced",
    min_signals: int | None = None,
    strict_baseline: bool = False,
    exceedance_threshold: float | None = None,
    min_baseline_s: float = MIN_BASELINE_SECONDS,
    trace_p95_ratio_threshold: float | None = None,
    log_err_delta_threshold: float = 0.05,
    trace_err_delta_threshold: float | None = None,
    jsd_threshold: float | None = None,
) -> DiffReport:
    """Compare baseline (``before``) vs target (``after``) telemetry snapshots."""
    if mode == "strict":
        exc_thr = (
            STRICT_EXCEEDANCE_THRESHOLD if exceedance_threshold is None else exceedance_threshold
        )
        jsd_thr = STRICT_JSD_THRESHOLD if jsd_threshold is None else jsd_threshold
        tr_ratio_thr = (
            STRICT_TRACE_P95_RATIO_THRESHOLD
            if trace_p95_ratio_threshold is None
            else trace_p95_ratio_threshold
        )
        tr_err_thr = (
            STRICT_TRACE_ERR_DELTA_THRESHOLD
            if trace_err_delta_threshold is None
            else trace_err_delta_threshold
        )
        req_signals = 2 if min_signals is None else max(1, min_signals)
    else:
        exc_thr = (
            BALANCED_EXCEEDANCE_THRESHOLD if exceedance_threshold is None else exceedance_threshold
        )
        jsd_thr = BALANCED_JSD_THRESHOLD if jsd_threshold is None else jsd_threshold
        tr_ratio_thr = (
            BALANCED_TRACE_P95_RATIO_THRESHOLD
            if trace_p95_ratio_threshold is None
            else trace_p95_ratio_threshold
        )
        tr_err_thr = (
            BALANCED_TRACE_ERR_DELTA_THRESHOLD
            if trace_err_delta_threshold is None
            else trace_err_delta_threshold
        )
        req_signals = 1 if min_signals is None else max(1, min_signals)
    all_services = sorted(set(before.services()) | set(after.services()))
    mods = sorted(set(before.modalities()) | set(after.modalities()))
    refs = sorted(set(before.source_refs) | set(after.source_refs))
    warnings = list(dict.fromkeys([*before.warnings, *after.warnings]))
    base_span = _window_span_s(before)
    after_span = _window_span_s(after)

    if not all_services or not mods:
        return DiffReport(
            system_id=after.system_id or before.system_id,
            verdict="WAIT",
            exit_code=2,
            verdict_reasons=["No telemetry series found in the provided windows."],
            modalities_present=mods,
            baseline_duration_s=base_span,
            after_duration_s=after_span,
            warnings=warnings,
            source_refs=refs,
        )

    short_base = base_span is not None and base_span < min_baseline_s
    if short_base:
        assert base_span is not None
        warnings.append(f"short_baseline_warning:baseline_s={base_span:.1f}<{min_baseline_s:.1f}")

    # Index metrics/logs/spans by service
    m_keys = sorted(set(before.metrics) | set(after.metrics))
    svc_mdeltas: dict[str, list[MetricDelta]] = {s: [] for s in all_services}
    svc_exc_counts: dict[str, list[int]] = {s: [0, 0] for s in all_services}
    sufficient_data = False

    for key in m_keys:
        svc, mname = key.split(":", 1) if ":" in key else (key, "value")
        b_pts = before.metrics.get(key, [])
        a_pts = after.metrics.get(key, [])
        b_arr = np.asarray([p[1] for p in b_pts], dtype="float64")
        a_arr = np.asarray([p[1] for p in a_pts], dtype="float64")
        b_arr = b_arr[np.isfinite(b_arr)]
        a_arr = a_arr[np.isfinite(a_arr)]
        if b_arr.size < 2 or a_arr.size < 2:
            continue
        if b_arr.size >= MIN_METRIC_POINTS and a_arr.size >= MIN_METRIC_POINTS:
            sufficient_data = True
        hit, n_tot = exceedance_counts(b_arr, a_arr)
        svc_exc_counts[svc][0] += hit
        svc_exc_counts[svc][1] += n_tot
        cusum, ewma, rz_max = _cusum_ewma_split(b_arr, a_arr)
        b_med = float(np.median(b_arr))
        a_med = float(np.median(a_arr))
        ratio = float(a_med / b_med) if abs(b_med) > 1e-9 else None
        svc_mdeltas[svc].append(
            MetricDelta(
                service=svc,
                metric=mname,
                before_median=round(b_med, 6),
                after_median=round(a_med, 6),
                ratio=round(ratio, 4) if ratio is not None else None,
                delta=round(a_med - b_med, 6),
                exceedance_rate=round(hit / n_tot, 4) if n_tot else 0.0,
                cusum_peak=round(cusum, 4),
                ewma_peak=round(ewma, 4),
                max_robust_z=round(rz_max, 4),
                before_points=int(b_arr.size),
                after_points=int(a_arr.size),
            )
        )

    b_logs_by_s: dict[str, list[LogEvent]] = {s: [] for s in all_services}
    a_logs_by_s: dict[str, list[LogEvent]] = {s: [] for s in all_services}
    for row in before.logs:
        b_logs_by_s[row.service].append(row)
    for row in after.logs:
        a_logs_by_s[row.service].append(row)

    b_sp_by_s: dict[str, list[float]] = {s: [] for s in all_services}
    a_sp_by_s: dict[str, list[float]] = {s: [] for s in all_services}
    b_sp_err: dict[str, list[bool]] = {s: [] for s in all_services}
    a_sp_err: dict[str, list[bool]] = {s: [] for s in all_services}
    for sp in before.spans:
        b_sp_by_s[sp.service].append(sp.duration_ms)
        b_sp_err[sp.service].append(sp.is_error)
    for sp in after.spans:
        a_sp_by_s[sp.service].append(sp.duration_ms)
        a_sp_err[sp.service].append(sp.is_error)

    if (
        len(before.logs) >= MIN_LOG_SAMPLE_FOR_REGRESS
        and len(after.logs) >= MIN_LOG_SAMPLE_FOR_REGRESS
    ):
        sufficient_data = True
    if (
        len(before.spans) >= MIN_TRACE_SAMPLE_FOR_REGRESS
        and len(after.spans) >= MIN_TRACE_SAMPLE_FOR_REGRESS
    ):
        sufficient_data = True

    # Peer-relative silence arrays (M22/M25)
    log_norm = np.asarray([len(b_logs_by_s[s]) for s in all_services], dtype="float64")
    log_post = np.asarray([len(a_logs_by_s[s]) for s in all_services], dtype="float64")
    lp_drop, _lp_ex, lp_z = compute_silence_arrays(log_norm, log_post)

    tr_norm = np.asarray([len(b_sp_by_s[s]) for s in all_services], dtype="float64")
    tr_post = np.asarray([len(a_sp_by_s[s]) for s in all_services], dtype="float64")
    tp_drop, _tp_ex, tp_z = compute_silence_arrays(tr_norm, tr_post)
    hard_silent_svc = detect_hard_silent_service(all_services, tr_norm, tr_post)

    facts: list[ServiceDiffFacts] = []
    evidence: list[DiffEvidence] = []

    for idx, svc in enumerate(all_services):
        md = svc_mdeltas[svc]
        cusum_max = max((d.cusum_peak for d in md), default=0.0)
        ewma_max = max((d.ewma_peak for d in md), default=0.0)
        rz_max = max((d.max_robust_z for d in md), default=0.0)
        hit, n_tot = svc_exc_counts[svc]
        exc_rate = float(hit / n_tot) if n_tot else 0.0

        bl = b_logs_by_s[svc]
        al = a_logs_by_s[svc]
        le_b = float(np.mean([1.0 if _is_error_log(r) else 0.0 for r in bl])) if bl else 0.0
        le_a = float(np.mean([1.0 if _is_error_log(r) else 0.0 for r in al])) if al else 0.0
        le_d = le_a - le_b
        jsd, unseen = _jsd_and_unseen([r.message for r in bl], [r.message for r in al])

        bsp = b_sp_by_s[svc]
        asp = a_sp_by_s[svc]
        p50_b = float(np.percentile(bsp, 50)) if bsp else None
        p50_a = float(np.percentile(asp, 50)) if asp else None
        p95_b = float(np.percentile(bsp, 95)) if bsp else None
        p95_a = float(np.percentile(asp, 95)) if asp else None
        p95_r = (p95_a / max(p95_b, 1e-6)) if (p95_b is not None and p95_a is not None) else None
        te_b = float(np.mean([1.0 if e else 0.0 for e in b_sp_err[svc]])) if b_sp_err[svc] else 0.0
        te_a = float(np.mean([1.0 if e else 0.0 for e in a_sp_err[svc]])) if a_sp_err[svc] else 0.0
        te_d = te_a - te_b
        is_hard_silent = hard_silent_svc == svc

        reasons: list[str] = []
        if exc_rate > exc_thr:
            reasons.append(f"metric_exceedance:{exc_rate:.3f}>{exc_thr:.3f}")
            best_m = max(md, key=lambda d: d.exceedance_rate)
            evidence.append(
                _ev(
                    svc,
                    "metrics",
                    f"{best_m.metric} shifted median {best_m.before_median:.4g} -> "
                    f"{best_m.after_median:.4g} (exceedance={exc_rate:.3f}, cusum={cusum_max:.2f})",
                )
            )
        if len(al) >= MIN_LOG_SAMPLE_FOR_REGRESS and le_d >= log_err_delta_threshold:
            reasons.append(f"log_error_rate_delta:{le_d:.3f}>={log_err_delta_threshold:.3f}")
            evidence.append(
                _ev(
                    svc,
                    "logs",
                    f"log error rate {le_b:.3f} -> {le_a:.3f} "
                    f"(delta={le_d:+.3f}, n_before={len(bl)}, n_after={len(al)})",
                )
            )
        if len(al) >= _MIN_JSD_DOCS and len(bl) >= _MIN_JSD_DOCS and jsd >= jsd_thr:
            reasons.append(f"log_template_shift_jsd:{jsd:.3f}>={jsd_thr:.3f}")
            evidence.append(
                _ev(
                    svc,
                    "logs",
                    f"log template JSD={jsd:.3f}, unseen_ratio={unseen:.3f}",
                )
            )
        if (
            len(asp) >= MIN_TRACE_SAMPLE_FOR_REGRESS
            and len(bsp) >= MIN_TRACE_SAMPLE_FOR_REGRESS
            and p95_r is not None
            and p95_r >= tr_ratio_thr
        ):
            reasons.append(f"trace_p95_ratio:{p95_r:.2f}x>={tr_ratio_thr:.2f}x")
            assert p95_b is not None and p95_a is not None
            evidence.append(
                _ev(
                    svc,
                    "traces",
                    f"trace p95 {p95_b:.2f}ms -> {p95_a:.2f}ms ({p95_r:.2f}x)",
                )
            )
        if len(asp) >= MIN_TRACE_SAMPLE_FOR_REGRESS and te_d >= tr_err_thr:
            reasons.append(f"trace_error_rate_delta:{te_d:.3f}>={tr_err_thr:.3f}")
            evidence.append(
                _ev(
                    svc,
                    "traces",
                    f"trace error rate {te_b:.3f} -> {te_a:.3f} (delta={te_d:+.3f})",
                )
            )
        if is_hard_silent:
            reasons.append("hard_silent_service_span_drop>=98%")
            evidence.append(
                _ev(
                    svc,
                    "silence",
                    (
                        f"trace spans dropped {len(bsp)} -> {len(asp)} "
                        "while peer services stayed alive"
                    ),
                )
            )

        facts.append(
            ServiceDiffFacts(
                service=svc,
                regressed=bool(reasons),
                reasons=reasons,
                metric_cusum_max=round(cusum_max, 4),
                metric_ewma_max=round(ewma_max, 4),
                metric_exceedance_rate=round(exc_rate, 4),
                metric_max_robust_z=round(rz_max, 4),
                log_before_count=len(bl),
                log_after_count=len(al),
                log_err_before=round(le_b, 4),
                log_err_after=round(le_a, 4),
                log_err_delta=round(le_d, 4),
                log_template_jsd=round(jsd, 4),
                log_unseen_ratio=round(unseen, 4),
                log_peer_drop_frac=round(float(lp_drop[idx]), 4),
                log_drop_z=round(float(lp_z[idx]), 4),
                trace_before_count=len(bsp),
                trace_after_count=len(asp),
                trace_p50_before_ms=round(p50_b, 3) if p50_b is not None else None,
                trace_p50_after_ms=round(p50_a, 3) if p50_a is not None else None,
                trace_p95_before_ms=round(p95_b, 3) if p95_b is not None else None,
                trace_p95_after_ms=round(p95_a, 3) if p95_a is not None else None,
                trace_p95_ratio=round(p95_r, 4) if p95_r is not None else None,
                trace_err_before=round(te_b, 4),
                trace_err_after=round(te_a, 4),
                trace_err_delta=round(te_d, 4),
                trace_peer_drop_frac=round(float(tp_drop[idx]), 4),
                trace_drop_z=round(float(tp_z[idx]), 4),
                hard_silent=is_hard_silent,
                metrics=md,
            )
        )

    # Relative blame score across services
    cm = max((f.metric_cusum_max for f in facts), default=0.0) or 1.0
    lm = max((max(f.log_err_delta, f.log_template_jsd) for f in facts), default=0.0) or 1.0
    tm = (
        max(
            (
                max(
                    max(0.0, math.log(max(f.trace_p95_ratio or 1.0, 1e-6))),
                    max(0.0, f.trace_err_delta),
                )
                for f in facts
            ),
            default=0.0,
        )
        or 1.0
    )
    sm = max((max(f.log_peer_drop_frac, f.trace_peer_drop_frac) for f in facts), default=0.0) or 1.0
    has_m = any(f.metrics for f in facts)
    has_l = any(f.log_after_count > 0 or f.log_before_count > 0 for f in facts)
    has_t = any(f.trace_after_count > 0 or f.trace_before_count > 0 for f in facts)
    wt = (0.45 if has_m else 0.0) + (0.25 if has_l else 0.0) + (0.30 if has_t else 0.0) or 1.0
    for f in facts:
        m_part = (f.metric_cusum_max / cm) if has_m else 0.0
        l_part = (max(0.0, f.log_err_delta, f.log_template_jsd) / lm) if has_l else 0.0
        t_raw = max(
            max(0.0, math.log(max(f.trace_p95_ratio or 1.0, 1e-6))),
            max(0.0, f.trace_err_delta),
        )
        t_part = (t_raw / tm) if has_t else 0.0
        peak_drop = max(f.log_peer_drop_frac, f.trace_peer_drop_frac)
        s_boost = 1.0 if f.hard_silent else (0.15 * peak_drop / sm)
        base_s = (0.45 * m_part + 0.25 * l_part + 0.30 * t_part) / wt
        bonus = 0.5 if f.hard_silent else s_boost * 0.2
        f.score = round(min(1.0, base_s + bonus), 4)

    facts.sort(key=lambda f: (-int(f.regressed), -int(f.hard_silent), -f.score, f.service))

    # Disagreement check (metrics vs logs/traces)
    disagreements: list[str] = []
    top_m = max(facts, key=lambda f: f.metric_exceedance_rate)
    top_l = max(facts, key=lambda f: max(f.log_err_delta, f.log_template_jsd))
    top_t = max(facts, key=lambda f: f.trace_p95_ratio or 0.0)
    if (
        top_m.metric_exceedance_rate > exc_thr
        and max(top_l.log_err_delta, top_l.log_template_jsd)
        >= max(log_err_delta_threshold, jsd_thr)
        and top_m.service != top_l.service
    ):
        disagreements.append(f"metrics_point_to={top_m.service} vs logs_point_to={top_l.service}")
    if (
        top_m.metric_exceedance_rate > exc_thr
        and (top_t.trace_p95_ratio or 0.0) >= tr_ratio_thr
        and top_m.service != top_t.service
    ):
        disagreements.append(f"metrics_point_to={top_m.service} vs traces_point_to={top_t.service}")

    for f in facts:
        if f.reasons and not f.hard_silent and len(f.reasons) < req_signals:
            f.regressed = False
    regressed = [f for f in facts if f.regressed]
    if not sufficient_data:
        verdict: Literal["PASS", "REGRESS", "WAIT"] = "WAIT"
        exit_code = 2
        verdict_reasons = ["Insufficient sample count in before/after windows to judge safely."]
    elif strict_baseline and short_base:
        verdict = "WAIT"
        exit_code = 2
        assert base_span is not None
        verdict_reasons = [
            f"Baseline span {base_span:.1f}s is below required "
            f"{min_baseline_s:.1f}s (--strict-baseline)."
        ]
    elif regressed:
        verdict = "REGRESS"
        exit_code = 1
        verdict_reasons = [f"{f.service}: {', '.join(f.reasons)}" for f in regressed[:5]]
    else:
        verdict = "PASS"
        exit_code = 0
        verdict_reasons = [
            "No service exceeded metric, log, trace, or silence regression thresholds."
        ]

    return DiffReport(
        system_id=after.system_id or before.system_id,
        verdict=verdict,
        exit_code=exit_code,
        verdict_reasons=verdict_reasons,
        modalities_present=mods,
        baseline_duration_s=round(base_span, 2) if base_span is not None else None,
        after_duration_s=round(after_span, 2) if after_span is not None else None,
        top_service=facts[0].service if facts else None,
        hard_silent_service=hard_silent_svc,
        disagreements=disagreements,
        warnings=warnings,
        services=facts,
        evidence=evidence,
        source_refs=refs,
    )


def render_diff_markdown(report: DiffReport) -> str:
    """Render a concise GitHub PR-comment-ready Markdown summary."""
    icon = {"PASS": "PASS", "REGRESS": "REGRESS", "WAIT": "WAIT"}[report.verdict]
    lines = [
        f"## OpsWeave Diff: **{icon}**",
        "",
        f"- **System:** `{report.system_id}` | "
        f"**Modalities:** {', '.join(report.modalities_present) or 'none'}",
    ]
    if report.baseline_duration_s is not None:
        lines.append(f"- **Baseline span:** `{report.baseline_duration_s:.0f}s`")
    if report.hard_silent_service:
        lines.append(
            f"- **Silent-service alert:** `{report.hard_silent_service}` "
            "lost >=98% of spans while peers stayed alive."
        )
    lines.append("")
    lines.append("### Verdict reasons")
    for r in report.verdict_reasons:
        lines.append(f"- {r}")
    if report.disagreements:
        lines.append("")
        lines.append("### Cross-signal disagreements")
        for d in report.disagreements:
            lines.append(f"- `{d}`")
    if report.warnings:
        lines.append("")
        lines.append("### Warnings")
        for w in report.warnings:
            lines.append(f"- `{w}`")
    if report.services:
        lines.extend(
            [
                "",
                "| Service | Status | Score | Metric exc. | "
                "Log err delta | Trace p95 ratio | Span drop |",
                "|---|---|---:|---:|---:|---:|---:|",
            ]
        )
        for s in report.services[:10]:
            st = "REGRESS" if s.regressed else "ok"
            pr = f"{s.trace_p95_ratio:.2f}x" if s.trace_p95_ratio is not None else "n/a"
            lines.append(
                f"| `{s.service}` | {st} | {s.score:.3f} | {s.metric_exceedance_rate:.3f} | "
                f"{s.log_err_delta:+.3f} | {pr} | {s.trace_peer_drop_frac:.0%} |"
            )
    if report.evidence:
        lines.extend(["", "### Hashed evidence"])
        for ev in report.evidence[:12]:
            lines.append(
                f"- `{ev.evidence_id}` (`{ev.sha256[:12]}`) "
                f"**{ev.service}** [{ev.modality}]: {ev.summary}"
            )
    lines.extend(["", f"> {report.disclaimer} (`is_causal={str(report.is_causal).lower()}`)"])
    return "\n".join(lines) + "\n"
