# Threat Model & Security Controls (Initial Draft)

- **Supply chain / tampering (Phase 3):** Pin HF SHA `8b6c06a7a15bcecdbf70b611a13b789c5925dc17`; verify SHA-256 on every downloaded file; disable HF telemetry.
- **Path traversal (Phase 3):** Resolved-path containment checks reject `..` and absolute target escapes in downloader and preprocessor.
- **Secret exposure (All):** `.gitignore` blocks `.env`, keys, raw data, model weights, and quarantine files.
- **Data egress (Phase 8):** `OPSWEAVE_ALLOW_REMOTE_LLM=false` default; remote providers disabled unless explicitly configured.
- **Prompt injection (Phase 7/8):** Untrusted data isolation, read-only allowlisted tools, no shell/mutation tools.
- **API/DB attacks (Phase 9):** Parameterised queries, SSRF allowlists, auth/RBAC before external deployment.