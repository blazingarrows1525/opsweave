# Milestone Report — Phases 0-3 & Phase 4 (Metrics-Only Baseline)

## Objective
Complete environment/hardware audit, research & framework reconnaissance, monorepo foundation (`uv.lock`), pinned `RE1-OB` canonical data pipeline, and leakage-audited `M0/M1/M4` metrics-only baselines — without starting backend API or frontend UI work.

## Repository state before work
Empty directory (`c:\Users\ASUS\Desktop\langch`), not yet initialised as a Git repository.

## Changes made
- Initialised Git (`main`) and full `src/opsweave/` modular monolith skeleton (Section 5 layout).
- Completed Phase 0 hardware report and Phase 1 research, dataset feasibility, framework matrix, architecture, ADRs (0001-0005), risk register, threat model, and canonical data dictionary v1.0.0.
- Created `pyproject.toml` + `uv.lock` on Python 3.12.13 with minimal Milestone 1 dependencies only (53 installed packages).
- Implemented pinned `RE1-OB` downloader (SHA-256 verification, path traversal checks, `dataset_inventory.csv`), case validator/quarantine reporter, bounded-memory per-case zstd Parquet preprocessor (13.38M canonical rows), deterministic grouped split builder (`event_grouped`, `leave_one_fault_out`, `leave_one_service_out`), leakage-free M0/M1 detectors, M4 supervised CV rankers, and evaluation runner.
- Added unit, Hypothesis property, contract, security, and real-data integration tests.

## Files created or modified
- Root: `README.md`, `CONTRIBUTING.md`, `LICENSE`, `.gitignore`, `.env.example`, `pyproject.toml`, `uv.lock`, `Makefile`, `.github/workflows/ci.yml`
- Docs: `docs/research/*`, `docs/architecture/*`, `docs/architecture/decisions/ADR-0001..0005`, `docs/risks/risk_register.md`, `docs/data_dictionary/canonical_schema_v1.md`, `docs/security/threat_model.md`, `docs/operations/local_setup.md`, `docs/experiment_reports/*`
- Configs: `configs/data/rcaeval_re1ob.yaml`, `configs/models/m0_m1_metrics_baseline.yaml`
- Package & scripts: `src/opsweave/{config,common,schemas,ingestion/rcaeval,preprocessing,metrics,evaluation}/*`, `scripts/{inspect_environment,download_datasets,validate_dataset,preprocess_telemetry,evaluate_model}.py`
- Manifests (tracked): `data/manifests/{rcaeval_re1ob_manifest.json,dataset_inventory.csv,rcaeval_re1ob_splits.json}`
- Tests: `tests/{unit,contract,integration}/*`

## Frameworks/dependencies added and why
See `docs/research/framework_selection.md` (`pydantic`, `pydantic-settings`, `pyyaml`, `structlog`, `pyarrow`, `polars`, `pandas`, `numpy`, `scipy`, `scikit-learn`, `lightgbm`, `huggingface-hub`; dev: `pytest`, `pytest-cov`, `hypothesis`, `ruff`, `mypy`, `types-pyyaml`). Deferred packages (`drain3`, `torch`, `networkx`, `qdrant-client`, `docling`, `langchain`, `langgraph`, `ragas`, `mlflow`, `arize-phoenix`, `fastapi`, `sqlalchemy`, `next.js`) were NOT installed.

## Data sources and versions
- `phamquiluan/RCAEval` HF dataset @ `8b6c06a7a15bcecdbf70b611a13b789c5925dc17` (MIT), subset `RE1-OB` (125 cases, 251 files, 32,161,713 bytes).

## Commands executed
- `uv sync --python 3.12`
- `uv run python scripts/inspect_environment.py`
- `uv run ruff format --check src tests scripts`
- `uv run ruff check src tests scripts`
- `uv run mypy src/opsweave`
- `uv run python scripts/download_datasets.py --config configs/data/rcaeval_re1ob.yaml`
- `uv run python scripts/validate_dataset.py --config configs/data/rcaeval_re1ob.yaml`
- `uv run python scripts/preprocess_telemetry.py --config configs/data/rcaeval_re1ob.yaml`
- `uv run python scripts/evaluate_model.py --config configs/models/m0_m1_metrics_baseline.yaml`
- `uv run pytest -v`

## Tests executed & Test results
- `ruff format --check src tests scripts` -> **32 files already formatted** (pass)
- `ruff check src tests scripts` -> **All checks passed!** (pass)
- `mypy src/opsweave` (`strict = true`) -> **Success: no issues found in 23 source files** (pass)
- `pytest -v` -> **16 passed in 5.52s** (unit, Hypothesis property, contract, security, integration)

## Model/benchmark metrics
See full tables in `docs/experiment_reports/milestone_1_re1ob_metrics_baseline.md`:
- `M0a_random_uniform`: Acc@1 = `0.0640`, MRR = `0.2290`
- `M1c_cusum` (unsupervised): Acc@1 = `0.7120`, Acc@3 = `0.8960`, MRR = `0.8180`, NDCG@5 = `0.8604`
- `M4a_metrics_logreg`: Acc@1 = `0.8400` (`event_grouped`), `0.8800` (`leave_one_fault_out`), `0.8320` (`leave_one_service_out`)
- `M4b_metrics_lightgbm`: Acc@1 = `0.8400` (`event_grouped`), `0.7360` (`leave_one_fault_out`), `0.8080` (`leave_one_service_out`)
- `M0c_frequency_prior`: Acc@1 = `0.0000` (`event_grouped` and `leave_one_service_out`) — confirms zero service-identity leakage
- Robust Z > 3.5 point diagnostic: F1 = `0.7442`, median delay = `6.0 s`, p90 = `13.0 s` (`125/125` detected)

## GPU/CPU/RAM/disk measurements
- CPU-only run (`gpu_used=false`), evaluation runtime = `332.568 s`, Python evaluation working set observed at ~540.1 MiB.
- Host RAM free during audit: `2.67 GiB` (dropped to `1.54 GiB` during eval alongside desktop apps).
- GPU measured idle: RTX 3060 Laptop GPU, `6144 MiB` total, `1636 MiB` used, `4359 MiB` free (display attached), driver `621.47`, `nvcc 12.6.20`. PyTorch CUDA: `NOT_MEASURED`.
- Disk: `30.67 MiB` raw, `83.11 MiB` processed canonical Parquet, `277.96 GiB` free.

## Security considerations
- Revision-pinned HF download with SHA-256 verification and telemetry disabled.
- Resolved-path containment checks reject traversal (`..` / absolute paths).
- Raw datasets, quarantine outputs, `.env`, and model artefacts gitignored.
- Remote LLM egress disabled by default (`OPSWEAVE_ALLOW_REMOTE_LLM=false`).

## Known failures and limitations
- `re1ob_productcatalogservice_cpu_3` has 99,312 missing values (40.76%) and co-scheduled Sock Shop entity prefixes (`carts`, `catalogue`, `front-end`, `orders`, `InboundPassthroughClusterIpv4`).
- `RE1-OB` is metric-only (no logs/traces/topology); `loss` (`M1c` Acc@1 = 0.32) and `delay` (0.40) remain weak.
- `scikit-learn 1.10` `FutureWarning`: `LogisticRegression(C=...)` deprecated in favour of `alpha=1/C`.
- Evaluation runtime (`332.57 s`) dominated by ~1,681 single-threaded `IsolationForest` fits.
- Cross-system generalisation (`RE1-SS`, `RE1-TT`), multimodal fusion (`RE2-OB`), RAG, LangGraph, API, and UI are `NOT_MEASURED`.
- Docker daemon stopped; live OpenTelemetry Demo deferred.

## Decisions made
ADR-0001 through ADR-0005 recorded in `docs/architecture/decision_log.md`.

## Acceptance criteria status
- [x] Phase 0: Environment/hardware facts verified, no destructive changes, resource budgets known.
- [x] Phase 1: Literature/dataset/framework audits complete, RE1-OB selected and storage-feasible.
- [x] Phase 2: `src` layout, `uv.lock`, ruff/mypy/pytest passing, CI workflow created.
- [x] Phase 3: Pinned RE1-OB ingested, validated, zero silent drops, canonical Parquet + grouped split manifests created.
- [x] Phase 4 (metrics slice): M0/M1/M4 metrics baselines reproducible, leakage-audited, outperform naive baseline on all splits.
- [ ] Phase 4 (logs M2 & traces M3 on `RE2-OB` / cross-system `RE1-SS`, `RE1-TT`): not yet executed.
- [ ] GitHub Actions remote CI execution: not yet measured (no remote pushed yet).
- [ ] Backend API & Frontend UI: intentionally deferred per model-first rule.

## Next milestone
**Milestone 2:** Cross-system metrics holdout (`RE1-SS` + `RE1-TT`, ~84.46 MiB) + fix sklearn `alpha=1/C` warning + speed up detector loops, then ingest `RE2-OB` (879.75 MiB) for **Phase 4 M2 (Drain3 log anomaly baseline)** and **Phase 4 M3 (distributed trace features)** + **Phase 6 temporal dependency graph**.

## Exact next actions
1. Switch `LogisticRegression(C=...)` to `alpha=1.0 / C` and re-verify identical CV metrics with zero warnings.
2. Add `configs/data/rcaeval_re1ss.yaml` and `configs/data/rcaeval_re1tt.yaml` for E10 cross-system holdout evaluation.
3. Verify free disk/RAM before downloading `RE2-OB` (879.75 MiB); inspect real `logs.parquet` and `traces.parquet` schemas before locking canonical `LogRecord`/`TraceSpan` schemas.
4. Implement Drain3 template parsing + secret redaction + TF-IDF/LogReg baseline (M2) and trace critical-path/error-propagation analysis (M3).