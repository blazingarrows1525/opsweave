"""Secret, PII, high-cardinality ID redaction, and untrusted-text sanitisation."""

from __future__ import annotations

import re

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("AWS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("BEARER_TOKEN", re.compile(r"(?i)bearer\s+[a-z0-9\-._~+/]+=*")),
    ("API_KEY_KV", re.compile(r"(?i)(api[_-]?key|token|secret|password|passwd)\s*[:=]\s*\S+")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("IPV4", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("UUID", re.compile(r"(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")),
)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    re.compile(r"(?i)disregard\s+(all\s+)?(system|previous)\s+(prompt|instructions)"),
    re.compile(r"(?i)execute\s+(shell|bash|powershell|cmd|command)"),
    re.compile(r"(?i)</?\s*(system|assistant|tool_call)\s*>"),
)


def redact_sensitive_text(text: str) -> tuple[str, list[str]]:
    """Redact credentials, tokens, emails, IPs, and UUIDs; return (clean_text, tags)."""
    out = text
    tags: list[str] = []
    for label, pattern in _PATTERNS:
        if pattern.search(out):
            tags.append(label)
            if label == "API_KEY_KV":

                def _mask_kv(match: re.Match[str], lbl: str = label) -> str:
                    return f"{match.group(1)}=[REDACTED_{lbl}]"

                out = pattern.sub(_mask_kv, out)
            else:
                out = pattern.sub(f"[REDACTED_{label}]", out)
    return out, tags


def detect_prompt_injection_signals(text: str) -> list[str]:
    """Flag potential prompt-injection directives inside untrusted logs or runbooks."""
    hits: list[str] = []
    for pat in _PROMPT_INJECTION_PATTERNS:
        m = pat.search(text)
        if m:
            hits.append(m.group(0)[:80])
    return hits


def normalise_log_for_mining(text: str) -> str:
    """Mask high-cardinality IDs and sensitive values before template mining."""
    redacted, _ = redact_sensitive_text(text)
    redacted = re.sub(r"\b0x[0-9a-fA-F]+\b", "<HEX>", redacted)
    redacted = re.sub(r"\b[A-Z0-9]{10}\b", "<SKU>", redacted)
    redacted = re.sub(r"\b\d+\b", "<NUM>", redacted)
    return redacted


def wrap_untrusted_evidence(
    evidence_id: str, text: str, *, tag_name: str = "untrusted_evidence"
) -> str:
    """Wrap external telemetry/document text with explicit passive-data XML delimiters."""
    safe_tag = re.sub(r"[^a-zA-Z0-9_]", "_", tag_name)
    safe_text = re.sub(
        rf"</\s*{re.escape(safe_tag)}\s*>",
        "[ESCAPED_CLOSE_TAG]",
        text,
        flags=re.IGNORECASE,
    )
    safe_text = safe_text.replace("</untrusted_evidence>", "[ESCAPED_CLOSE_TAG]")
    safe_text = re.sub(
        r"</?\s*(system|assistant|tool_call)\s*>",
        "[ESCAPED_ROLE_TAG]",
        safe_text,
        flags=re.IGNORECASE,
    )
    return f'<{safe_tag} id="{evidence_id}">\n{safe_text}\n</{safe_tag}>'
