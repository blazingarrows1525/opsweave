"""Verify incident summaries, postmortems, and AI claims against observed telemetry."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from opsweave.common.redaction import redact_sensitive_text
from opsweave.common.security import sha256_bytes
from opsweave.connectors.snapshot import TelemetrySnapshot
from opsweave.diff.engine import DiffReport, ServiceDiffFacts, compare_snapshots

FindingKind = Literal[
    "NUMERIC_CONTRADICTION",
    "UNSUPPORTED_NUMBER",
    "CAUSAL_OVERCLAIM",
    "SILENT_SERVICE_BLIND_SPOT",
    "SIGNAL_DISAGREEMENT",
    "SHORT_BASELINE_CONTEXT",
]
Severity = Literal["HIGH", "MEDIUM", "INFO"]

_CAUSAL_RE = re.compile(
    r"\b(caused by|directly caused|root cause (?:is|was)|definitively proves?|"
    r"proves? that|proved that|was the culprit|definitely broke)\b",
    re.IGNORECASE,
)
_HEDGE_RE = re.compile(
    r"\b(hypothesis|consistent with|correlat(?:ed|ion)|suspect(?:ed)?|"
    r"may have|might have|appears? to|possible|not causal certainty)\b",
    re.IGNORECASE,
)
_HEALTHY_CLAIM_RE = re.compile(
    r"\b(no errors?|healthy|unaffected|normal|fine|no issues?|quiet)\b",
    re.IGNORECASE,
)
# Numeric claims with units meaningful for telemetry comparisons
_MULT_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(?:x|times)\b", re.IGNORECASE)
_PCT_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*%")
_MS_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(ms|milliseconds?|s|sec|seconds?)\b", re.I)

_LAT_WORDS = ("latency", "slow", "p95", "p50", "duration", "response time", "timeout")
_ERR_WORDS = ("error", "fail", "5xx", "exception", "fault")


class ClaimFinding(BaseModel):
    """One deterministic discrepancy or caution found in a draft report."""

    finding_id: str
    kind: FindingKind
    severity: Severity
    line: int | None = None
    service: str | None = None
    excerpt: str
    message: str
    observed_values: list[float] = Field(default_factory=list)


class VerifyReport(BaseModel):
    """Result of ``opsweave verify`` comparing prose claims to hashed telemetry."""

    system_id: str
    verdict: Literal["PASS", "NEEDS_REVISION", "BLOCKED"]
    exit_code: int
    draft_sha256: str
    services_checked: list[str] = Field(default_factory=list)
    claims_checked: int = 0
    findings: list[ClaimFinding] = Field(default_factory=list)
    diff_verdict: Literal["PASS", "REGRESS", "WAIT"]
    hard_silent_service: str | None = None
    is_causal: Literal[False] = False
    disclaimer: str = "Correlation is not causal certainty."


def _fid(kind: str, line: int | None, msg: str) -> str:
    return f"vf-{sha256_bytes(f'{kind}|{line}|{msg}'.encode())[:10]}"


def _service_aliases(service: str) -> list[str]:
    base = service.split(":", 1)[-1].lower()
    return [service.lower(), base] if base != service.lower() else [service.lower()]


def _mentioned_services(line_text: str, services: list[str]) -> list[str]:
    low = line_text.lower()
    found: list[str] = []
    for svc in services:
        if any(
            re.search(rf"(?<![\w-]){re.escape(a)}(?![\w-])", low) for a in _service_aliases(svc)
        ):
            found.append(svc)
    return found


def _collect_facts(
    svc_facts: list[ServiceDiffFacts],
    kind: Literal["mult", "pct", "ms"],
    line_low: str,
) -> list[float]:
    vals: list[float] = []
    want_lat = any(w in line_low for w in _LAT_WORDS)
    want_err = any(w in line_low for w in _ERR_WORDS)
    for f in svc_facts:
        if kind == "mult":
            if f.trace_p95_ratio is not None:
                vals.append(f.trace_p95_ratio)
            for md in f.metrics:
                if md.ratio is not None:
                    vals.append(md.ratio)
        elif kind == "pct":
            if want_err or not want_lat:
                vals.extend(
                    [
                        f.log_err_after * 100.0,
                        f.log_err_before * 100.0,
                        abs(f.log_err_delta) * 100.0,
                        f.trace_err_after * 100.0,
                        f.trace_err_before * 100.0,
                        abs(f.trace_err_delta) * 100.0,
                    ]
                )
            vals.extend(
                [
                    f.metric_exceedance_rate * 100.0,
                    f.log_peer_drop_frac * 100.0,
                    f.trace_peer_drop_frac * 100.0,
                ]
            )
            for md in f.metrics:
                if md.ratio is not None:
                    vals.append(abs(md.ratio - 1.0) * 100.0)
        else:
            for opt in (
                f.trace_p50_before_ms,
                f.trace_p50_after_ms,
                f.trace_p95_before_ms,
                f.trace_p95_after_ms,
            ):
                if opt is not None:
                    vals.append(opt)
            for md in f.metrics:
                vals.extend([md.before_median, md.after_median])
    return sorted({round(v, 4) for v in vals})


def _matches_any(
    claimed: float, observed: list[float], *, kind: Literal["mult", "pct", "ms"]
) -> bool:
    for obs in observed:
        if kind == "pct":
            if abs(claimed - obs) <= 5.0:
                return True
        else:
            tol = max(0.15 * max(abs(obs), 1e-6), 0.25 if kind == "mult" else 2.0)
            if abs(claimed - obs) <= tol:
                return True
    return False


def verify_draft_against_diff(draft_text: str, diff: DiffReport) -> VerifyReport:
    """Verify a Markdown/text incident summary against a computed DiffReport."""
    clean_draft, _ = redact_sensitive_text(draft_text)
    draft_hash = sha256_bytes(clean_draft.encode("utf-8"))
    services = [s.service for s in diff.services]
    facts_map = {s.service: s for s in diff.services}
    findings: list[ClaimFinding] = []
    claims_checked = 0
    all_mentioned: set[str] = set()

    for line_no, raw_line in enumerate(clean_draft.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("```"):
            continue
        low = line.lower()
        mentioned = _mentioned_services(line, services)
        all_mentioned.update(mentioned)
        scope = [facts_map[s] for s in mentioned] if mentioned else diff.services

        # 1. Causal overclaim without hedging
        cm = _CAUSAL_RE.search(line)
        if cm and not _HEDGE_RE.search(line):
            claims_checked += 1
            findings.append(
                ClaimFinding(
                    finding_id=_fid("CAUSAL_OVERCLAIM", line_no, line),
                    kind="CAUSAL_OVERCLAIM",
                    severity="MEDIUM",
                    line=line_no,
                    service=mentioned[0] if mentioned else None,
                    excerpt=line[:180],
                    message=(
                        f"Unhedged causal wording ('{cm.group(0)}'). "
                        "Correlation is not causal certainty — frame as a hypothesis."
                    ),
                )
            )

        # 2. Numeric claims: multipliers (e.g. 4x), percentages (e.g. 42%), durations (e.g. 250ms)
        if scope:
            specs: tuple[tuple[re.Pattern[str], Literal["mult", "pct", "ms"]], ...] = (
                (_MULT_RE, "mult"),
                (_PCT_RE, "pct"),
                (_MS_RE, "ms"),
            )
            for pattern, kind in specs:
                for match in pattern.finditer(line):
                    claimed = float(match.group(1))
                    if kind == "ms":
                        unit = match.group(2).lower()
                        if unit == "s" or unit.startswith("sec"):
                            claimed *= 1000.0
                    claims_checked += 1
                    observed = _collect_facts(scope, kind, low)
                    if not observed:
                        findings.append(
                            ClaimFinding(
                                finding_id=_fid("UNSUPPORTED_NUMBER", line_no, match.group(0)),
                                kind="UNSUPPORTED_NUMBER",
                                severity="HIGH",
                                line=line_no,
                                service=mentioned[0] if mentioned else None,
                                excerpt=line[:180],
                                message=(
                                    f"Claimed '{match.group(0)}' has no matching telemetry "
                                    f"signal in the provided window."
                                ),
                            )
                        )
                    elif not _matches_any(claimed, observed, kind=kind):
                        findings.append(
                            ClaimFinding(
                                finding_id=_fid("NUMERIC_CONTRADICTION", line_no, match.group(0)),
                                kind="NUMERIC_CONTRADICTION",
                                severity="HIGH",
                                line=line_no,
                                service=mentioned[0] if mentioned else None,
                                excerpt=line[:180],
                                message=(
                                    f"Claimed '{match.group(0)}' does not match observed "
                                    f"{kind} values ({', '.join(f'{v:g}' for v in observed[:6])})."
                                ),
                                observed_values=observed[:8],
                            )
                        )

        # 3. False "healthy / no errors" claim on a silently vanished service
        if mentioned and _HEALTHY_CLAIM_RE.search(line):
            for svc in mentioned:
                sf = facts_map[svc]
                if (
                    sf.hard_silent
                    or sf.trace_peer_drop_frac >= 0.80
                    or sf.log_peer_drop_frac >= 0.80
                ):
                    claims_checked += 1
                    findings.append(
                        ClaimFinding(
                            finding_id=_fid("SILENT_SERVICE_BLIND_SPOT", line_no, svc),
                            kind="SILENT_SERVICE_BLIND_SPOT",
                            severity="HIGH",
                            line=line_no,
                            service=svc,
                            excerpt=line[:180],
                            message=(
                                f"Draft marks '{svc}' healthy/quiet, but its telemetry dropped "
                                f"(spans {sf.trace_before_count}->{sf.trace_after_count}, "
                                f"peer_drop={sf.trace_peer_drop_frac:.0%}; "
                                f"logs {sf.log_before_count}->{sf.log_after_count})."
                            ),
                        )
                    )

    # 4. Whole-report omission of a hard-silent service (M22/M25 blind spot)
    if diff.hard_silent_service and diff.hard_silent_service not in all_mentioned:
        sf = facts_map[diff.hard_silent_service]
        findings.append(
            ClaimFinding(
                finding_id=_fid("SILENT_SERVICE_BLIND_SPOT", None, diff.hard_silent_service),
                kind="SILENT_SERVICE_BLIND_SPOT",
                severity="HIGH",
                service=diff.hard_silent_service,
                excerpt="(omitted from draft)",
                message=(
                    f"Hard-silent service '{diff.hard_silent_service}' lost spans "
                    f"({sf.trace_before_count}->{sf.trace_after_count}) while peers stayed alive, "
                    "yet the draft never mentions it."
                ),
            )
        )

    # 5. Cross-signal disagreement caution
    if (
        diff.disagreements
        and "disagree" not in clean_draft.lower()
        and "conflict" not in clean_draft.lower()
    ):
        findings.append(
            ClaimFinding(
                finding_id=_fid("SIGNAL_DISAGREEMENT", None, ";".join(diff.disagreements)),
                kind="SIGNAL_DISAGREEMENT",
                severity="MEDIUM",
                excerpt="; ".join(diff.disagreements),
                message=(
                    "Telemetry modalities disagree on the top service, but the draft does not "
                    "mention conflicting signals."
                ),
            )
        )

    # 6. Short baseline caution
    if diff.baseline_duration_s is not None and diff.baseline_duration_s < 600.0:
        findings.append(
            ClaimFinding(
                finding_id=_fid("SHORT_BASELINE_CONTEXT", None, str(diff.baseline_duration_s)),
                kind="SHORT_BASELINE_CONTEXT",
                severity="INFO",
                excerpt=f"baseline_duration_s={diff.baseline_duration_s:.1f}",
                message=(
                    f"Pre-alert baseline is only {diff.baseline_duration_s:.0f}s (<600s); "
                    "elevated false-alarm risk applies to conclusions."
                ),
            )
        )

    high = sum(1 for f in findings if f.severity == "HIGH")
    med = sum(1 for f in findings if f.severity == "MEDIUM")
    if high > 0:
        verdict: Literal["PASS", "NEEDS_REVISION", "BLOCKED"] = "BLOCKED"
        exit_code = 1
    elif med > 0:
        verdict = "NEEDS_REVISION"
        exit_code = 1
    else:
        verdict = "PASS"
        exit_code = 0

    return VerifyReport(
        system_id=diff.system_id,
        verdict=verdict,
        exit_code=exit_code,
        draft_sha256=draft_hash,
        services_checked=sorted(all_mentioned) or services,
        claims_checked=claims_checked,
        findings=findings,
        diff_verdict=diff.verdict,
        hard_silent_service=diff.hard_silent_service,
    )


def verify_draft_against_snapshots(
    draft_text: str,
    before: TelemetrySnapshot,
    after: TelemetrySnapshot,
) -> VerifyReport:
    """Run ``compare_snapshots`` and verify every claim in ``draft_text`` against it."""
    diff = compare_snapshots(before, after)
    return verify_draft_against_diff(draft_text, diff)


def render_verify_markdown(report: VerifyReport) -> str:
    """Render PR-comment / postmortem-review Markdown for ``opsweave verify``."""
    lines = [
        f"## OpsWeave Verify: **{report.verdict}**",
        "",
        f"- **System:** `{report.system_id}` | **Claims checked:** `{report.claims_checked}` "
        f"| **Draft SHA-256:** `{report.draft_sha256[:12]}`",
        f"- **Underlying telemetry verdict:** `{report.diff_verdict}`",
    ]
    if report.hard_silent_service:
        lines.append(f"- **Silent-service blind spot:** `{report.hard_silent_service}`")
    if report.findings:
        lines.extend(["", "### Findings"])
        for f in report.findings:
            loc = f"line {f.line}" if f.line is not None else "document"
            lines.append(f"- **[{f.severity}] `{f.kind}`** ({loc}): {f.message}")
            if f.excerpt:
                lines.append(f"  - Excerpt: `{f.excerpt}`")
    else:
        lines.extend(["", "All checked numbers, causal hedges, and silence checks passed."])
    lines.extend(["", f"> {report.disclaimer} (`is_causal={str(report.is_causal).lower()}`)"])
    return "\n".join(lines) + "\n"
