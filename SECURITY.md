# Security Policy

## Scope & Default Hardening

OpsWeave v1 is a **read-only** incident investigation assistant:

- No shell execution, no remote writes, no autonomous remediation.
- `OPSWEAVE_ALLOW_REMOTE_LLM=false` by default; `OllamaLocalProvider` enforces loopback-only SSRF protection, native role separation, passive XML delimiters, and a deterministic post-generation output safety filter.
- API keys fail closed in `OPSWEAVE_ENV=production` with RBAC (`viewer`, `analyst`, `admin`), rate limiting (`429`), and security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).
- Drain3 runs strictly in memory (`persistence_handler=None`) to avoid unsafe deserialisation.
- Supply-chain inventory: [docs/security/sbom.cdx.json](docs/security/sbom.cdx.json) (CycloneDX 1.5, generated from `uv.lock` via `scripts/generate_sbom.py`).

## Supported Versions

| Version | Supported |
|---|---|
| `0.1.x` (`main`) | Yes |

## Reporting a Vulnerability

Please report security issues **privately** via **GitHub Security Advisories** (`https://github.com/blazingarrows1525/opsweave/security/advisories/new`). Do **not** open public issues for exploitable vulnerabilities. We aim to acknowledge reports within 48 hours and provide remediation guidance promptly.
