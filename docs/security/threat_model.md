# Threat Model & Security Controls (Initial Draft)

- **Supply chain / tampering (Phase 3):** Pin HF SHA `8b6c06a7a15bcecdbf70b611a13b789c5925dc17`; verify SHA-256 on every downloaded file; disable HF telemetry.
- **Path traversal (Phase 3):** Resolved-path containment checks reject `..` and absolute target escapes in downloader and preprocessor.
- **Secret exposure (All):** `.gitignore` blocks `.env`, keys, raw data, model weights, and quarantine files.
- **Data egress (Phase 8):** `OPSWEAVE_ALLOW_REMOTE_LLM=false` default; remote providers disabled unless explicitly configured.
- **Prompt injection (Phase 7/8):** Untrusted data isolation, read-only allowlisted tools, no shell/mutation tools.
- **API/DB attacks (Phase 9):** Parameterised queries, SSRF allowlists, auth/RBAC before external deployment.
- **Drain3 / jsonpickle deserialisation (Phase 4 M2):** Use Drain3 strictly in-memory (persistence_handler=None); never deserialise untrusted jsonpickle state files.
- **API authentication & RBAC (Phase 9):** Key-based role resolution via `OPSWEAVE_API_KEY_*` environment variables (`viewer`, `analyst`, `admin`); constant-time comparison; audit log records `request_id`, role, action, target ID. Localhost loopback dev mode documented explicitly.
- **Browser & HTTP hardening (Phase 9/10):** Explicit CORS allowlist (`OPSWEAVE_CORS_ORIGINS`), in-memory sliding-window rate limit (`OPSWEAVE_RATE_LIMIT_RPM`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `poweredByHeader: false` in Next.js, session-only API key in React state (never persisted to `localStorage`).
- **Telemetry / LangSmith tracing egress (Phase 8):** `langgraph` pulls `langsmith==0.18.2` transitively; `LANGCHAIN_TRACING_V2` is unset by default so zero traces leave the host.
- **Local LLM SSRF containment (Phase 8):** `OllamaLocalProvider` restricts endpoints strictly to loopback (`127.0.0.1` / `localhost` / `::1`) unless `OPSWEAVE_ALLOW_REMOTE_LLM=true` is explicitly set.
