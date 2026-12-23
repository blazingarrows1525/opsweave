"""Filesystem safety, hashing, and identifier normalisation helpers."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

_SAFE_SEGMENT_RE = re.compile(r"[^a-z0-9._-]+")


def ensure_within_directory(base_dir: Path, target_path: Path) -> Path:
    """Resolve paths and reject path traversal outside ``base_dir``."""
    base_resolved = base_dir.resolve()
    target_resolved = target_path.resolve()
    try:
        target_resolved.relative_to(base_resolved)
    except ValueError as exc:
        msg = f"Path traversal rejected: {target_path} escapes {base_dir}"
        raise ValueError(msg) from exc
    return target_resolved


def safe_join(base_dir: Path, *parts: str) -> Path:
    """Join relative path parts safely, rejecting absolute parts and traversal."""
    for part in parts:
        candidate = Path(part)
        if candidate.is_absolute() or ".." in candidate.parts:
            msg = f"Unsafe relative path component rejected: {part!r}"
            raise ValueError(msg)
    return ensure_within_directory(base_dir, base_dir.joinpath(*parts))


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute hex SHA-256 checksum using bounded memory."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest().upper()


def sha256_bytes(data: bytes) -> str:
    """Compute hex SHA-256 checksum of bytes."""
    return hashlib.sha256(data).hexdigest().upper()


def normalise_service_name(raw_name: str) -> str:
    """Normalise raw entity prefix to a deterministic lowercase identifier."""
    cleaned = _SAFE_SEGMENT_RE.sub("-", raw_name.strip().lower()).strip("-")
    if not cleaned:
        msg = f"Cannot normalise empty service name: {raw_name!r}"
        raise ValueError(msg)
    return cleaned


def make_service_id(system_id: str, raw_name: str) -> str:
    """Build canonical service_id `{system_id}:{normalised_name}`."""
    sys_clean = normalise_service_name(system_id)
    svc_clean = normalise_service_name(raw_name)
    return f"{sys_clean}:{svc_clean}"


def classify_service_type(raw_name: str) -> str:
    """Label-free heuristic taxonomy for observed entity prefixes."""
    low = raw_name.strip().lower()
    if low in {
        "passthroughcluster",
        "inboundpassthroughclusteripv4",
        "frontend-external",
        "istio-ingressgateway",
    }:
        return "ingress_proxy"
    if low in {"main", "istio-proxy"}:
        return "sidecar_or_host"
    if any(tok in low for tok in ("redis", "valkey", "mongo", "mysql", "postgres", "db", "cache")):
        return "datastore"
    if low.endswith("service") or low in {
        "frontend",
        "carts",
        "catalogue",
        "orders",
        "payment",
        "user",
    }:
        return "microservice"
    return "unknown"
