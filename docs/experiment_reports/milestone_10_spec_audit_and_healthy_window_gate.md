# Milestone Report — Specification Audit and Healthy-Window Gate

**Date:** 2026-12-23
**Evidence:** `experiments/evaluation/e12_offline_no_fault_v1/results.json`, `tests/unit/test_healthy_window_gate.py`, `tests/integration/test_review_metrics_and_limits.py`, `tests/unit/test_migrations.py`, `frontend/tests/e2e/pages.spec.ts`

## Objective

Compare the repository with the master specification, phase by phase, using code and stored results instead of earlier status claims. Then fix the most serious gaps.

## Summary

The README said phases 0-12 were complete. The audit does not support that: **phases 0-6 meet their gates, and phases 7-12 are partial**. The research core is strong. The operational parts were weaker than claimed.

The most serious problem was in the main promise of the product. Given healthy telemetry, the abstention gate still named a root cause in `300/375` trials (`80.0%`). It now does so in `14/375` (`3.7%`).

## Phase status

| Phase | Status | Evidence, or what is missing |
|---|---|---|
| 0 Environment audit | Met | `hardware_capability_report.md`, `risk_register.md` |
| 1 Research and architecture | Met | `docs/research/`, ADRs 0001-0010 |
| 2 Foundations | Met | Lockfile, strict mypy, CI |
| 3 Data pipeline | Met | 735 RCAEval cases, pinned revision and hashes. LogHub was not used. |
| 4 Baselines | Met | `E0`-`E3` stored per suite |
| 5 Fusion | Met | `E4`-`E6`, `E10`, `E11`, calibration, SHAP |
| 6 Temporal graph | Met | `service_graph.py`; edges stay `is_causal=False` |
| 7 Retrieval | Partial | Lexical and dense search are benchmarked. No postmortems are ingested. No reranker, which the spec makes optional. |
| 8 Agent workflow | Partial | Pause and resume, durable checkpoints and claim checks now work. No agent tracing, node timeouts or cancellation. |
| 9 Backend | Partial | API, access control and migrations are tested on SQLite. PostgreSQL has never been run and its driver is not installed. Telemetry cannot be uploaded through the API. |
| 10 Frontend | Partial | All 10 routes pass browser, mobile and accessibility checks on snapshot data. No automated test uses a live backend, and stale data is not marked. |
| 11 Deployment | Partial | Containers have never been run. No load test and no container image scan. |
| 12 Research package | Partial | Reports, model cards and dataset cards exist. The notebook folders are empty, and there are no slides or paper draft. |

## Changes made

- **Abstention:** absolute healthy-window gate ([ADR-0010](../architecture/decisions/ADR-0010-healthy-window-gate.md)).
- **Missing data:** gaps in uploaded telemetry are no longer read as zeros.
- **Claims:** a claim fails if it quotes a number its evidence does not contain, or evidence from another incident.
- **Human review:** the workflow now pauses, survives a restart, and resumes through `POST /api/v1/investigations/{id}/review`. Approval never upgrades an abstention.
- **Monitoring:** `/metrics` exists; before, Prometheus was set up to scrape a page that returned `404`. Four alert rules and a dashboard were added.
- **API limits:** bodies over 1 MiB get `413` (a 20 MB body used to be accepted). Validation errors no longer echo input.
- **Demo data:** the quickstart ground-truth labels were copied from the model's own answer. They now name the injected service.
- **Database:** migration `0002` adds an index that the models declared but migrations never created.
- **CI:** browser and accessibility tests, and vulnerability checks for Python and npm packages.

## Dependency added

`prometheus-client`, for the metrics endpoint.

## Data

RCAEval at revision `8b6c06a7a15bcecdbf70b611a13b789c5925dc17`: RE1 (`375` cases) for calibration, RE2 and RE3 (`360` cases) for the multimodal check.

## Commands

```bash
uv run --no-sync python scripts/evaluate_no_fault_false_alarms.py
uv run --no-sync ruff check src tests scripts
uv run --no-sync mypy src/opsweave
uv run --no-sync pytest
cd frontend && npm run typecheck && npm run e2e
```

## Test results

| Check | Result (local, 2026-12-23) |
|---|---|
| `pytest` | `80` passed (`58` before this work) |
| Browser, mobile and accessibility tests | `26` passed, on snapshot data |
| `mypy --strict` | No issues in `76` files |
| `ruff` lint and format | Clean |
| `docker compose --profile full-demo config` | Valid |
| `pip-audit` / `npm audit` | One ignored advisory / none |
| GitHub CI on this branch | Not run yet; the branch has not been pushed |

A live browser run against the real API approved one paused investigation and rejected another, then ran `225` stored incidents. That run was manual and is not in CI.

## Benchmark metrics

Metrics only, thresholds fitted on other folds:

| Policy | False alarms, no fault (95% CI) | Faults answered | Acc@1 when answering |
|---|---|---|---|
| Before | `80.0%` (`75.7-83.7%`) | `49.1%` | `90.2%` |
| Deployed | `3.7%` (`2.2-6.2%`) | `40.0%` | `94.0%` |

The cost is coverage: the system now answers fewer real faults. The deployed threshold gave the same false-alarm count when it was fitted on the other two systems.

## Resources

CPU only, `44` s for the RE1 replay. Peak RAM and API latency under load: `NOT_MEASURED`.

## Security considerations

- LightGBM `4.7.0` has a known flaw (`CVE-2026-92786`) with no fixed release. It needs a crafted model file, and OpsWeave loads only models it trained. CI ignores this one advisory.
- The dynamic security scan (HawkScan) was not run because no API key is configured.

## Known failures and limitations

- The false-alarm rate for incidents with logs or traces is `NOT_MEASURED`.
- Live `E12` trials on the OpenTelemetry Demo are `NOT_MEASURED`.
- Prometheus, Grafana and Compose configuration was validated but not run.
- Cross-signal contradictions are only counted when `flag_modality_disagreement` is set, and serving never sets it.
- There is no retention or deletion policy for stored investigations.

## Definition of done (spec section 25)

| Area | Passed | Not yet |
|---|---|---|
| Data and ML | 9 of 9 | |
| Graph, RAG, agents | 5 of 7 | Contradiction handling in serving; agent traces |
| Backend and frontend | 5 of 7 | Migrations on PostgreSQL; end-to-end tests on a live backend |
| Deployment and governance | 5 of 7 | Docker deployment never run; monitoring stack never run. CI passed on `main` before this work. |

## Next milestone, in order of value

1. Replay fault-free RE2 and RE3 logs and traces to measure multimodal false alarms. The raw data is already on disk.
2. Accept telemetry through the API, so users can investigate their own incidents without the CLI.
3. Run PostgreSQL in CI, with the driver installed and the migration test pointed at it.
4. Add optional OpenTelemetry tracing for each workflow node.
5. Add a retention policy and a small load test.
6. Run Compose and the live `E12` trials once Docker has enough free memory.
