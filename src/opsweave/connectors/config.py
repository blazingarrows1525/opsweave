"""Read-only live connector configuration (env vars + YAML, never prints secrets)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, Field, field_validator


def _validate_http_url(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().rstrip("/")
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        msg = f"Connector URL must use http:// or https:// with a host: {value!r}"
        raise ValueError(msg)
    return cleaned


class ConnectorConfig(BaseModel):
    """Strictly read-only endpoints for Prometheus/VictoriaMetrics, Loki, Tempo, and Jaeger."""

    system_id: str = "app"
    prom_url: str | None = None
    prom_query: str = '{__name__=~".+"}'
    prom_token_env: str = "OPSWEAVE_PROM_TOKEN"
    loki_url: str | None = None
    loki_query: str = '{service_name=~".+"}'
    loki_token_env: str = "OPSWEAVE_LOKI_TOKEN"
    tempo_url: str | None = None
    tempo_token_env: str = "OPSWEAVE_TEMPO_TOKEN"
    jaeger_url: str | None = None
    jaeger_services: list[str] = Field(default_factory=list)
    jaeger_token_env: str = "OPSWEAVE_JAEGER_TOKEN"
    timeout_s: float = Field(default=15.0, ge=1.0, le=120.0)
    max_points: int = Field(default=240, ge=10, le=2000)
    max_logs: int = Field(default=5000, ge=50, le=50000)
    max_traces: int = Field(default=200, ge=5, le=2000)

    @field_validator("prom_url", "loki_url", "tempo_url", "jaeger_url", mode="before")
    @classmethod
    def _check_url(cls, val: Any) -> str | None:
        if val is None:
            return None
        return _validate_http_url(str(val))

    def configured_backends(self) -> list[str]:
        out: list[str] = []
        if self.prom_url:
            out.append("prometheus")
        if self.loki_url:
            out.append("loki")
        if self.tempo_url:
            out.append("tempo")
        if self.jaeger_url:
            out.append("jaeger")
        return out

    def safe_summary(self) -> dict[str, Any]:
        """Return config metadata without ever revealing token values."""
        return {
            "system_id": self.system_id,
            "backends": self.configured_backends(),
            "prom_url": self.prom_url,
            "prom_token_set": bool(os.getenv(self.prom_token_env)),
            "loki_url": self.loki_url,
            "loki_token_set": bool(os.getenv(self.loki_token_env)),
            "tempo_url": self.tempo_url,
            "tempo_token_set": bool(os.getenv(self.tempo_token_env)),
            "jaeger_url": self.jaeger_url,
            "jaeger_token_set": bool(os.getenv(self.jaeger_token_env)),
            "timeout_s": self.timeout_s,
            "read_only": True,
        }


def resolve_token(env_name: str) -> str | None:
    """Read optional bearer token strictly from environment variable."""
    raw = os.getenv(env_name, "").strip()
    return raw or None


def load_connector_config(
    config_path: Path | None = None,
    *,
    prom_url: str | None = None,
    prom_query: str | None = None,
    loki_url: str | None = None,
    loki_query: str | None = None,
    tempo_url: str | None = None,
    jaeger_url: str | None = None,
    system_id: str | None = None,
) -> ConnectorConfig:
    """Load config from YAML file (if found), env vars, then explicit CLI overrides."""
    data: dict[str, Any] = {}
    candidates = (
        [config_path]
        if config_path is not None
        else [Path(".opsweave.yaml"), Path.home() / ".opsweave" / "connectors.yaml"]
    )
    for cand in candidates:
        if cand is not None and cand.exists():
            loaded = yaml.safe_load(cand.read_text(encoding="utf-8")) or {}
            if isinstance(loaded, dict):
                section = loaded.get("connectors", loaded)
                if isinstance(section, dict):
                    data.update(section)
            break

    env_map = {
        "prom_url": "OPSWEAVE_PROM_URL",
        "prom_query": "OPSWEAVE_PROM_QUERY",
        "loki_url": "OPSWEAVE_LOKI_URL",
        "loki_query": "OPSWEAVE_LOKI_QUERY",
        "tempo_url": "OPSWEAVE_TEMPO_URL",
        "jaeger_url": "OPSWEAVE_JAEGER_URL",
        "system_id": "OPSWEAVE_SYSTEM_ID",
    }
    for key, env_key in env_map.items():
        val = os.getenv(env_key)
        if val:
            data[key] = val

    overrides = {
        "prom_url": prom_url,
        "prom_query": prom_query,
        "loki_url": loki_url,
        "loki_query": loki_query,
        "tempo_url": tempo_url,
        "jaeger_url": jaeger_url,
        "system_id": system_id,
    }
    for key, val in overrides.items():
        if val is not None:
            data[key] = val

    return ConnectorConfig.model_validate(data)
