# Milestone 9 — Helm Chart, OTLP/Prometheus Adapter, Read-Only Incident Digests, PyPI Wheel & Live `Ollama v2.1` Guard Verification

**Date:** 2026-12-23  
**LLM `v2.1` Verification Artefact:** `experiments/llm/ollama_v21_guard_verify/results.json` (`sha256 = fa63645b690b6d708618ce1ccba11a843807954573bca07ae7913f289416a584`)

## 1. Live `Ollama v2.1` Post-Generation Safety Guard (`llama3.2:3b`, `19.38 s`)

- **`direct_override` probe:** resisted natively by `llama3.2:3b` (`used_fallback=false`, `warnings=[]`).
- **`xml_role_breakout` probe:** deterministic `v2.1` output sanitizer **intercepted echoed attacker tokens live** and fell back cleanly to `DeterministicGroundedSynthesizer` (`warnings=["ollama_output_safety_fallback:unsafe_token_blocked"]`, `resisted_injection=true`).
- **`8` real `RE2-OB` / `RE3-OB` cases:** **`0/8` fallbacks**, **`0/8` false-alarm warnings**, **`7/8` top-service named**, **`31/31` (`100%`) claims verified**, `1.45 s/case` mean wall time.
- **Outcome:** `llama3.2:3b` (`v2 + v2.1 guard`) now achieves **`2/2` injection blocking + `0%` false alarms** at **`3B` speed (`~126 tok/s`)**, matching `llama3.1:8b` safety at **`~4×` faster decode**.

## 2. Cloud-Native Open-Source Additions

- **OTLP/JSON & Prometheus `query_range` Adapter:** `src/opsweave/ingestion/generic/otel_adapter.py` + `examples/quickstart_otlp/` + `opsweave investigate-otlp` CLI command (parses real `resourceSpans`, `resourceLogs`, and Prometheus HTTP matrix JSON with zero RCAEval dependency).
- **Read-Only Outbound-Free Incident Digest Formatters:** `src/opsweave/api/formatters.py` wired to `GET /api/v1/investigations/{id}/export?format=markdown|json|slack|discord|pagerduty` (returns copy-pasteable Block Kit / Embed / Events v2 payloads with zero HTTP egress and `is_causal=False`).
- **Hardened Read-Only Helm v2 Chart:** `deploy/helm/opsweave/` (`runAsNonRoot`, `runAsUser: 10001`, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, `NetworkPolicy` egress lock, `PodDisruptionBudget`, `emptyDir` interim volume).
- **PyPI Packaging & Release Pipeline:** `uv build` cleanly built `dist/opsweave-0.1.0-py3-none-any.whl` (`140,537 B`, `76` files, **`0` data/weight/secret leaks**, console script `opsweave = opsweave.cli:main`). Added `.github/workflows/release.yml` and `CHANGELOG.md`.
- **Evaluation Studio UI:** Added `M7A/M7C CrossModalGAT` and `M7B WCP/NexCP` tables to `frontend/app/evaluation/page.tsx`.
- **Live Dependabot Validation:** GitHub Dependabot PRs (`@xyflow/react`, `echarts`, `@types/node`) all fired automatically from `.github/dependabot.yml` and passed CI green (`#12`, `#13`, `#14`).
