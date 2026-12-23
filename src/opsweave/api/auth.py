"""Hashed API-key RBAC authentication (fail-closed outside local development)."""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass
from typing import Literal

from fastapi import Header, HTTPException, status

Role = Literal["viewer", "analyst", "admin"]
_ROLE_RANK: dict[Role, int] = {"viewer": 1, "analyst": 2, "admin": 3}


@dataclass(frozen=True)
class AuthPrincipal:
    role: Role
    auth_mode: str


def _sha256_hex(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _configured_key_hashes() -> dict[Role, str]:
    out: dict[Role, str] = {}
    for role, env_name in (
        ("viewer", "OPSWEAVE_API_KEY_VIEWER"),
        ("analyst", "OPSWEAVE_API_KEY_ANALYST"),
        ("admin", "OPSWEAVE_API_KEY_ADMIN"),
    ):
        val = os.getenv(env_name, "").strip()
        if val:
            out[role] = _sha256_hex(val)  # type: ignore[index]
    return out


def resolve_principal(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> AuthPrincipal:
    """Authenticate caller via X-API-Key or Bearer token (constant-time SHA-256 compare)."""
    configured = _configured_key_hashes()
    env = os.getenv("OPSWEAVE_ENV", "development").strip().lower()

    token = (x_api_key or "").strip()
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    if not configured:
        if env == "development":
            return AuthPrincipal(role="admin", auth_mode="dev_unconfigured_keys")
        if os.getenv("OPSWEAVE_PUBLIC_DEMO_READONLY", "false").strip().lower() == "true":
            return AuthPrincipal(role="viewer", auth_mode="public_demo_readonly")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication keys not configured for non-development environment.",
        )

    if not token:
        if os.getenv("OPSWEAVE_PUBLIC_DEMO_READONLY", "false").strip().lower() == "true":
            return AuthPrincipal(role="viewer", auth_mode="public_demo_readonly")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing API key or Bearer token.",
        )

    candidate_hash = _sha256_hex(token)
    for role in ("admin", "analyst", "viewer"):
        expected = configured.get(role)
        if expected and hmac.compare_digest(candidate_hash, expected):
            return AuthPrincipal(role=role, auth_mode="api_key_sha256")

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid API key.",
    )


def require_role(principal: AuthPrincipal, minimum: Role) -> None:
    if _ROLE_RANK[principal.role] < _ROLE_RANK[minimum]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{principal.role}' lacks required permission '{minimum}'.",
        )
