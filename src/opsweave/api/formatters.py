"""Read-only outbound-free incident digest formatters (Slack, Discord, PagerDuty)."""

from __future__ import annotations

from typing import Any


def _top_line(report: dict[str, Any]) -> tuple[str, float, str]:
    ranked = report.get("ranked_candidates") or []
    if not ranked:
        return "none", 0.0, "ranking_score"
    top = ranked[0]
    kind = "calibrated_prob" if top.get("score_is_probability") else "ranking_score"
    return str(top.get("service_id", "unknown")), float(top.get("score", 0.0)), kind


def render_slack_blocks(
    report: dict[str, Any], attribution: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Build a Slack Block Kit message payload (read-only; never auto-sends)."""
    svc, score, kind = _top_line(report)
    status = str(report.get("status", "UNKNOWN"))
    inv_id = str(report.get("investigation_id", "unknown"))
    inc_id = str(report.get("incident_id", "unknown"))
    mods = ", ".join(report.get("data_availability") or ["none"])
    blocks: list[dict[str, Any]] = [
        {"type": "header", "text": {"type": "plain_text", "text": f"OpsWeave RCA: {inc_id}"}},
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Status:*\n`{status}`"},
                {"type": "mrkdwn", "text": f"*Top Candidate:*\n`{svc}` (`{score:.4f}`, {kind})"},
                {"type": "mrkdwn", "text": f"*Investigation:*\n`{inv_id}`"},
                {"type": "mrkdwn", "text": f"*Modalities:*\n{mods}"},
            ],
        },
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*Summary:* {report.get('summary', '')}"},
        },
    ]
    if attribution and attribution.get("conformal", {}).get("calibrated"):
        cf = attribution["conformal"]
        s90 = ", ".join(f"`{s}`" for s in cf["target_90_set"]) or "_empty (abstain)_"
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Conformal 90% Set (size={cf['target_90_size']}):* {s90}",
                },
            }
        )
    checks = report.get("read_only_next_checks") or []
    if checks:
        joined = "\n".join(f"• {c}" for c in checks[:5])
        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*Safe Read-Only Next Checks:*\n{joined}"},
            }
        )
    blocks.append(
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": "Read-only assistant — correlation != causation (`is_causal=False`).",
                }
            ],
        }
    )
    return {"blocks": blocks}


def render_discord_embed(
    report: dict[str, Any], attribution: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Build a Discord webhook embed payload (read-only; never auto-sends)."""
    svc, score, _ = _top_line(report)
    status = str(report.get("status", "UNKNOWN"))
    color = 0x34D399 if status == "SUPPORTED_HYPOTHESIS" else 0xFBBF24
    fields = [
        {"name": "Status", "value": f"`{status}`", "inline": True},
        {"name": "Top Candidate", "value": f"`{svc}` (`{score:.4f}`)", "inline": True},
        {
            "name": "Modalities",
            "value": ", ".join(report.get("data_availability") or ["none"]),
            "inline": True,
        },
    ]
    if attribution and attribution.get("conformal", {}).get("calibrated"):
        cf = attribution["conformal"]
        fields.append(
            {
                "name": f"Conformal 90% Set (n={cf['target_90_size']})",
                "value": ", ".join(cf["target_90_set"]) or "empty (abstain)",
                "inline": False,
            }
        )
    return {
        "embeds": [
            {
                "title": f"OpsWeave Investigation — {report.get('incident_id', 'unknown')}",
                "description": str(report.get("summary", ""))[:1000],
                "color": color,
                "fields": fields,
                "footer": {"text": "Read-only assistant | is_causal=False"},
            }
        ]
    }


def render_pagerduty_v2(
    report: dict[str, Any], attribution: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Build a PagerDuty Events API v2 payload template (placeholder routing key only)."""
    svc, score, kind = _top_line(report)
    status = str(report.get("status", "UNKNOWN"))
    severity = "warning" if status == "SUPPORTED_HYPOTHESIS" else "info"
    custom: dict[str, Any] = {
        "investigation_id": report.get("investigation_id"),
        "status": status,
        "top_candidate_service": svc,
        "top_candidate_score": round(score, 6),
        "score_type": kind,
        "is_causal": False,
        "read_only_next_checks": list(report.get("read_only_next_checks") or [])[:5],
    }
    if attribution and attribution.get("conformal", {}).get("calibrated"):
        custom["conformal_90_set"] = attribution["conformal"]["target_90_set"]
    return {
        "routing_key": "<SET_PAGERDUTY_ROUTING_KEY>",
        "event_action": "trigger",
        "dedup_key": f"opsweave:{report.get('investigation_id')}",
        "payload": {
            "summary": (
                f"[OpsWeave {status}] {report.get('incident_id')} -> top={svc} ({score:.3f})"
            ),
            "source": "opsweave-readonly",
            "severity": severity,
            "component": svc,
            "custom_details": custom,
        },
    }
