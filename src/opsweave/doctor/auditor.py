"""Audit telemetry snapshots or live stacks for silent-crash, skew, and false-alarm risks."""

from __future__ import annotations

from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from opsweave.common.redaction import detect_prompt_injection_signals
from opsweave.connectors.snapshot import TelemetrySnapshot
from opsweave.metrics.detectors import exceedance_counts
from opsweave.verification.verifier import HEALTHY_EXCEEDANCE_THRESHOLD

Severity = Literal["CRITICAL", "WARN", "INFO"]
MIN_BASELINE_SECONDS = 600.0
MIN_HEALTHY_SPANS_FOR_SILENCE = 50
MAX_CLOCK_SKEW_S = 60.0


class DoctorFinding(BaseModel):
    """One concrete observability gap or hygiene issue with a remediation hint."""

    check: str
    severity: Severity
    target: str
    summary: str
    remediation: str


class DoctorReport(BaseModel):
    """Structured output of ``opsweave doctor``."""

    system_id: str
    verdict: Literal["HEALTHY", "WARNINGS", "CRITICAL"]
    exit_code: int
    health_score: int = Field(ge=0, le=100)
    modalities_present: list[str] = Field(default_factory=list)
    services_audited: list[str] = Field(default_factory=list)
    duration_by_modality_s: dict[str, float] = Field(default_factory=dict)
    findings: list[DoctorFinding] = Field(default_factory=list)
    is_causal: Literal[False] = False
    disclaimer: str = "Audit checks telemetry observability only; not a causal diagnosis."


def _span_of(times: list[float]) -> tuple[float, float, float] | None:
    if len(times) < 2:
        return None
    s = sorted(times)
    return s[0], s[-1], max(0.0, s[-1] - s[0])


def audit_snapshot(
    snap: TelemetrySnapshot,
    *,
    min_duration_s: float = MIN_BASELINE_SECONDS,
    max_skew_s: float = MAX_CLOCK_SKEW_S,
) -> DoctorReport:
    """Audit a TelemetrySnapshot for real-world RCA & monitoring blind spots."""
    services = snap.services()
    mods = snap.modalities()
    findings: list[DoctorFinding] = []
    durations: dict[str, float] = {}
    ranges: dict[str, tuple[float, float]] = {}

    if not mods:
        findings.append(
            DoctorFinding(
                check="NO_TELEMETRY",
                severity="CRITICAL",
                target=snap.system_id,
                summary="No metrics, logs, or traces were loaded.",
                remediation="Configure PROM/LOKI/TEMPO URLs or pass valid snapshot files.",
            )
        )
        return DoctorReport(
            system_id=snap.system_id,
            verdict="CRITICAL",
            exit_code=1,
            health_score=0,
            modalities_present=[],
            services_audited=[],
            findings=findings,
        )

    # 1. Coverage across modalities
    if len(mods) < 2:
        findings.append(
            DoctorFinding(
                check="MISSING_MODALITIES",
                severity="WARN",
                target=snap.system_id,
                summary=f"Only {mods[0]} present; cross-signal disagreement checks are blind.",
                remediation="Add at least one second modality (logs or OTLP traces).",
            )
        )

    # 2. Window depth per modality (M21/M23 finding)
    m_times = [t for pts in snap.metrics.values() for t, _ in pts]
    l_times = [ev.time_s for ev in snap.logs]
    t_times = [sp.time_s for sp in snap.spans]
    for name, times in (("metrics", m_times), ("logs", l_times), ("traces", t_times)):
        bounds = _span_of(times)
        if bounds is None:
            continue
        durations[name] = round(bounds[2], 2)
        ranges[name] = (bounds[0], bounds[1])
        if bounds[2] < min_duration_s:
            findings.append(
                DoctorFinding(
                    check="BASELINE_DEPTH",
                    severity="WARN",
                    target=name,
                    summary=(
                        f"{name} covers only {bounds[2]:.0f}s (<{min_duration_s:.0f}s "
                        "recommended quiet baseline)."
                    ),
                    remediation=(
                        "Collect >=10 minutes of pre-alert baseline before gating alerts or "
                        "deploys (short baselines sharply elevate false alarms)."
                    ),
                )
            )

    # 3. Cross-modality clock skew (M24 Nezha quirk)
    if len(ranges) >= 2:
        mids = {k: 0.5 * (v[0] + v[1]) for k, v in ranges.items()}
        max_k = max(mids, key=lambda k: mids[k])
        min_k = min(mids, key=lambda k: mids[k])
        skew = mids[max_k] - mids[min_k]
        if skew > max_skew_s:
            findings.append(
                DoctorFinding(
                    check="CLOCK_SKEW",
                    severity="CRITICAL" if skew > 3600.0 else "WARN",
                    target=f"{min_k}_vs_{max_k}",
                    summary=(f"Median timestamp skew of {skew:.1f}s between {min_k} and {max_k}."),
                    remediation=(
                        "Verify NTP sync and UTC epoch units (s/ms/us/ns) across telemetry "
                        "emitters before correlating events across signals."
                    ),
                )
            )

    # 4. Metric gaps and self-consistency (false-alarm risk on healthy baselines)
    for key, pts in sorted(snap.metrics.items()):
        if len(pts) < 8:
            continue
        ts = np.asarray([p[0] for p in pts], dtype="float64")
        vals = np.asarray([p[1] for p in pts], dtype="float64")
        vals = vals[np.isfinite(vals)]
        diffs = np.diff(ts)
        med_dt = float(np.median(diffs[diffs > 0])) if np.any(diffs > 0) else 0.0
        if med_dt > 0.0 and float(np.max(diffs)) > 5.0 * med_dt:
            findings.append(
                DoctorFinding(
                    check="HIGH_SPARSITY",
                    severity="INFO",
                    target=key,
                    summary=(
                        f"Largest scrape gap ({float(np.max(diffs)):.1f}s) exceeds 5x "
                        f"median interval ({med_dt:.1f}s)."
                    ),
                    remediation="Check scraper timeouts, pod restarts, or dropped OTLP batches.",
                )
            )
        if vals.size >= 12:
            half = vals.size // 2
            hit, total = exceedance_counts(vals[:half], vals[half:])
            rate = hit / total if total else 0.0
            if rate > HEALTHY_EXCEEDANCE_THRESHOLD:
                findings.append(
                    DoctorFinding(
                        check="NOISY_BASELINE_METRIC",
                        severity="WARN",
                        target=key,
                        summary=(
                            f"Second half diverges from first half at exceedance={rate:.2f} "
                            f"(>{HEALTHY_EXCEEDANCE_THRESHOLD:.2f}) — high false-alarm risk "
                            "if this window is healthy."
                        ),
                        remediation=(
                            "Confirm the window contains no incident, or widen baseline / use "
                            "opsweave calibrate on healthy history."
                        ),
                    )
                )

    # 5. Missing span status codes (M24 Nezha quirk)
    if snap.spans:
        missing_sc = sum(1 for sp in snap.spans if not sp.has_status_code)
        if missing_sc > 0:
            pct = missing_sc / len(snap.spans)
            findings.append(
                DoctorFinding(
                    check="MISSING_SPAN_STATUS",
                    severity="WARN" if pct >= 0.5 else "INFO",
                    target="traces",
                    summary=(
                        f"{missing_sc}/{len(snap.spans)} ({pct:.0%}) spans lack explicit "
                        "statusCode / error tags."
                    ),
                    remediation=(
                        "Ensure OpenTelemetry instrumentation sets status.code or "
                        "http.response.status_code on spans so error spikes are visible."
                    ),
                )
            )

    # 6. Silent-crash observability risk (M22/M25 PodFailure blind spot)
    span_counts = {s: 0 for s in services}
    for sp in snap.spans:
        span_counts[sp.service] = span_counts.get(sp.service, 0) + 1
    for svc in services:
        if snap.spans and span_counts.get(svc, 0) == 0:
            findings.append(
                DoctorFinding(
                    check="SILENT_CRASH_RISK",
                    severity="WARN",
                    target=svc,
                    summary=f"Service '{svc}' emits metrics/logs but 0 trace spans.",
                    remediation=(
                        "Enable OTel tracing for this service so dead-service drops show up."
                    ),
                )
            )
        elif 0 < span_counts.get(svc, 0) < MIN_HEALTHY_SPANS_FOR_SILENCE:
            findings.append(
                DoctorFinding(
                    check="LOW_SPAN_VOLUME",
                    severity="INFO",
                    target=svc,
                    summary=(
                        f"Service '{svc}' has only {span_counts[svc]} spans "
                        f"(<{MIN_HEALTHY_SPANS_FOR_SILENCE}); hard-silence detector cannot trigger."
                    ),
                    remediation="Collect a longer window or verify trace sampling ratio.",
                )
            )

    # 7. Unredacted secrets & prompt-injection strings in logs
    if snap.redactions_applied > 0:
        findings.append(
            DoctorFinding(
                check="UNREDACTED_SECRETS_IN_LOGS",
                severity="CRITICAL",
                target="logs",
                summary=(
                    f"Detected and masked {snap.redactions_applied} secret/PII pattern(s) "
                    "while loading logs (values not stored or printed)."
                ),
                remediation="Scrub tokens, keys, emails, and IPs at the OTel Collector edge.",
            )
        )
    inj_hits = sum(len(detect_prompt_injection_signals(ev.message)) for ev in snap.logs)
    if inj_hits > 0:
        findings.append(
            DoctorFinding(
                check="PROMPT_INJECTION_IN_LOGS",
                severity="WARN",
                target="logs",
                summary=(
                    f"Found {inj_hits} prompt-injection-like string(s) inside log bodies; "
                    "unsafe to pass raw logs directly to LLM SRE agents."
                ),
                remediation="Keep LLM tools behind OpsWeave redaction and untrusted-data framing.",
            )
        )

    penalties = {"CRITICAL": 25, "WARN": 10, "INFO": 2}
    score = max(0, 100 - sum(penalties[f.severity] for f in findings))
    has_crit = any(f.severity == "CRITICAL" for f in findings)
    has_warn = any(f.severity == "WARN" for f in findings)
    verdict: Literal["HEALTHY", "WARNINGS", "CRITICAL"] = (
        "CRITICAL" if has_crit else ("WARNINGS" if has_warn else "HEALTHY")
    )
    exit_code = 1 if has_crit else 0

    return DoctorReport(
        system_id=snap.system_id,
        verdict=verdict,
        exit_code=exit_code,
        health_score=score,
        modalities_present=mods,
        services_audited=services,
        duration_by_modality_s=durations,
        findings=findings,
    )


def render_doctor_markdown(report: DoctorReport) -> str:
    """Render concise Markdown audit report for ``opsweave doctor``."""
    lines = [
        f"## OpsWeave Doctor: **{report.verdict}** (score: `{report.health_score}/100`)",
        "",
        f"- **System:** `{report.system_id}` | **Services:** `{len(report.services_audited)}` "
        f"| **Modalities:** {', '.join(report.modalities_present) or 'none'}",
    ]
    if report.duration_by_modality_s:
        spans = ", ".join(f"{k}={v:.0f}s" for k, v in sorted(report.duration_by_modality_s.items()))
        lines.append(f"- **Window depth:** {spans}")
    if report.findings:
        lines.extend(["", "### Findings"])
        for f in report.findings:
            lines.append(f"- **[{f.severity}] `{f.check}`** (`{f.target}`): {f.summary}")
            lines.append(f"  - Fix: {f.remediation}")
    else:
        lines.extend(["", "No blind spots or telemetry hygiene issues found."])
    lines.extend(["", f"> {report.disclaimer}"])
    return "\n".join(lines) + "\n"
