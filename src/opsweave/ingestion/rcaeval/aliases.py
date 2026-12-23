"""Cross-modality service name alias resolution verified against real RCAEval files."""

from __future__ import annotations

from opsweave.common.security import make_service_id, normalise_service_name

# Verified in docs/data_dictionary/re2ob_schema_audit.md:
# RE2-OB traces.parquet uses "frontendservice", whereas metrics/logs use "frontend".
_SYSTEM_SERVICE_ALIASES: dict[str, dict[str, str]] = {
    "ob": {
        "frontendservice": "frontend",
    },
}


def resolve_canonical_service_id(system_id: str, raw_service_name: str) -> str:
    """Resolve raw entity/container/trace serviceName to canonical `{system}:{service}`."""
    sys_norm = normalise_service_name(system_id)
    svc_norm = normalise_service_name(raw_service_name)
    aliased = _SYSTEM_SERVICE_ALIASES.get(sys_norm, {}).get(svc_norm, svc_norm)
    return make_service_id(sys_norm, aliased)
