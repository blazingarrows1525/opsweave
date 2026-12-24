"""Read-only Prometheus Alertmanager webhook v4 parser, HMAC verifier & deduplicator."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

WEBHOOK_SIGNATURE_HEADER = "X-OpsWeave-Signature-256"


def compute_webhook_signature(raw_body: bytes, secret: str) -> str:
    """Compute ``sha256=<hex>`` HMAC signature over raw webhook request bytes."""
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_webhook_signature(
    raw_body: bytes, signature_header: str | None, secret: str
) -> tuple[bool, str]:
    """Verify ``X-OpsWeave-Signature-256: sha256=<hex>`` in constant time."""
    if not signature_header or not signature_header.strip():
        return False, "missing_signature"
    provided = signature_header.strip()
    if not provided.startswith("sha256=") or len(provided) != 71:
        return False, "invalid_signature"
    expected = compute_webhook_signature(raw_body, secret)
    if not hmac.compare_digest(provided.lower(), expected):
        return False, "invalid_signature"
    return True, "ok"


class AlertmanagerAlert(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    status: str = "firing"
    labels: dict[str, str] = Field(default_factory=dict)
    annotations: dict[str, str] = Field(default_factory=dict)
    starts_at: str | None = Field(default=None, alias="startsAt")
    ends_at: str | None = Field(default=None, alias="endsAt")
    fingerprint: str | None = None


class AlertmanagerWebhookPayload(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    version: str = "4"
    status: str = "firing"
    receiver: str = "opsweave"
    common_labels: dict[str, str] = Field(default_factory=dict, alias="commonLabels")
    alerts: list[AlertmanagerAlert] = Field(default_factory=list)


def parse_alertmanager_incidents(
    payload: AlertmanagerWebhookPayload,
) -> list[dict[str, Any]]:
    """Convert Alertmanager firing alerts into deduplicated OpsWeave incident payloads."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for alert in payload.alerts:
        if alert.status.lower() != "firing":
            continue
        labels = {**payload.common_labels, **alert.labels}
        alert_name = labels.get("alertname", "unknown_alert")
        service = labels.get("service") or labels.get("app") or labels.get("job") or "unknown"
        ns = labels.get("namespace") or labels.get("system") or "default"
        fp = (
            alert.fingerprint
            or hashlib.sha256(
                f"{alert_name}|{service}|{ns}|{alert.starts_at or ''}".encode()
            ).hexdigest()[:16]
        )
        inc_id = f"alertmanager:{fp}"
        if inc_id in seen:
            continue
        seen.add(inc_id)
        out.append(
            {
                "incident_id": inc_id,
                "source_dataset": "alertmanager",
                "source_case_id": fp,
                "system_id": ns,
                "environment": labels.get("env", "production"),
                "fault_type": alert_name,
                "available_modalities": ["metrics"],
                "metadata_json": {
                    "service": service,
                    "severity": labels.get("severity", "warning"),
                    "summary": alert.annotations.get("summary", ""),
                    "starts_at": alert.starts_at,
                    "receiver": payload.receiver,
                },
            }
        )
    return out
