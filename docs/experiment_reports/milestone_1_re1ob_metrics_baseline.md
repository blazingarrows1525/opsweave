# Milestone Report — Milestone 1 (Phases 0–3 + Phase 4 Metrics-Only Baseline)

## Objective
Audit host hardware, benchmark ecosystem, and dependencies; establish the reproducible `src`-layout repository, `uv` lockfile, canonical v1.0.0 data contracts, and revision-pinned RE1-OB ingestion pipeline; evaluate leakage-free M0/M1/M4 metrics-only baselines under incident-grouped CV; and audit the real RE2-OB multimodal schema before starting M2/M3.

## Repository state before work
Started as an empty workspace (`.git` initialised with no commits). Prior session drafted Phases 0–2 docs, `src/opsweave` skeleton, `uv.lock`, and downloaded/preprocessed RE1-OB (`125` cases). No evaluation output or model artefact manifest existed yet, and an earlier evaluation run exited without producing `results.json`.

## Changes made
- Audited RE1-OB real schema and uncovered two upstream data-integrity anomalies (`re1ob_productcatalogservice_cpu_3` stale Sock Shop series + 4,138 missing `load`/`error` rows; `re1ob_cartservice_disk_3` ephemeral `frontend-check_mem`) plus 3 metric names missing from per-family features (`latency-50`, `latency-90`, `workload`).
- Bumped detector feature set to `metrics_v1.1.0` adding `rz_latency_50`, `rz_latency_90`, `rz_workload`, and added an exact C-backed `ewm` fast path for finite series in `_ewma_scores`.
- Classified `InboundPassthroughClusterIpv4` as `ingress_proxy` in `security.py` and added it to `infra_noise_prefixes` (secondary diagnostic only).
- Upgraded `runner.py` with train-fold `GroupKFold` Platt-calibrated `M4c_metrics_logreg_platt`, constant-baseline Brier skill scores, valid-114 vs warning-11 diagnostics, progress logging, and §9.8 model artefact persistence (`artifact_manifest.json` + `.joblib` SHA-256 checksums).
- Changed `downloader.py` to upsert `dataset_inventory.csv` by `(dataset_name, case_id)` instead of overwriting.
- Added missing §22 docs (`data_flow.md`, `troubleshooting.md`), RE1-SS / RE1-TT configs (unfetched), and verified real RE2-OB schema audit (`re2ob_checkoutservice_cpu_1`, 10.15 MiB).
- Added unit tests for EWMA fast-path equivalence, new metric-family features, and proxy taxonomy.

## Files created or modified
- Modified: `src/opsweave/metrics/detectors.py`, `src/opsweave/common/security.py`, `src/opsweave/evaluation/runner.py`, `src/opsweave/ingestion/rcaeval/downloader.py`, `configs/models/m0_m1_metrics_baseline.yaml`, `pyproject.toml`, `tests/unit/test_detectors_and_splits.py`, `docs/research/dataset_feasibility.md`
- Created: `docs/architecture/data_flow.md`, `docs/operations/troubleshooting.md`, `docs/data_dictionary/re2ob_schema_audit.md`, `configs/data/rcaeval_re1ss.yaml`, `configs/data/rcaeval_re1tt.yaml`, `docs/experiment_reports/milestone_1_re1ob_metrics_baseline.md`
- Generated (gitignored): `experiments/metrics/re1ob_m0_m1_v1/results.json`, `experiments/metrics/re1ob_m0_m1_v1/candidate_features.parquet`, `artifacts/re1ob_m0_m1_v1/artifact_manifest.json`, `artifacts/re1ob_m0_m1_v1/*.joblib`

## Frameworks/dependencies added and why
No new packages installed beyond the audited Milestone 1 lockfile (`uv.lock` SHA-256: `4DCB1A29BD3AC2BBB0AC0CB563046F6D2FF714253B20A667C79AFFE634A8D79E`). `joblib` is bundled transitively with `scikit-learn`.

## Data sources and versions
- **RE1-OB (`phamquiluan/RCAEval`, MIT):** pinned HF revision `8b6c06a7a15bcecdbf70b611a13b789c5925dc17`; manifest `rcaeval-re1ob-8b6c06a7`; 125 cases (`114 valid`, `11 warning`, `0 quarantined`); `262,603` wide rows -> `13,385,542` canonical long points; raw `30.67 MiB`, processed `83.11 MiB`.
- **RE2-OB schema sample (inspection only):** `re2ob_checkoutservice_cpu_1` (`10.15 MiB`) fetched to gitignored `data/raw/rcaeval_re2ob_schema_sample/`.
- **Split manifest SHA-256:** `EF51351FE0E06B822D2B011FABFC0ACB2EAE6B58157FF8A37C234E74C50CF23C`.
- **Lineage hashes:** `incidents` `0C3D967F...3AACF`, `services` `C3C6A62E...A3F0`, `quality_reports` `070A34A6...AF96`, `artifact_manifest.json` `D7E7403C...0F737`.
- **LogHub / OpenTelemetry Demo:** `NOT_DOWNLOADED` / deferred.

## Commands executed
- `uv run ruff format src tests scripts` / `uv run ruff check src tests scripts`
- `uv run mypy src/opsweave`
- `uv run pytest -m "not integration"` and `uv run pytest -v`
- `uv run python scripts/preprocess_telemetry.py --config configs/data/rcaeval_re1ob.yaml`
- `uv run python scripts/evaluate_model.py --config configs/models/m0_m1_metrics_baseline.yaml`
- HF API tree inspection and `re2ob_checkoutservice_cpu_1` sample schema inspection.

## Tests executed & Test results
- `ruff check` & `ruff format --check`: **PASS** (`All checks passed!`)
- `mypy src/opsweave` (strict): **PASS** (`Success: no issues found in 23 source files`)
- `pytest -v` (unit + contract + security + Hypothesis property + RE1-OB integration): **18/18 PASS** in `7.21s`

## Model/benchmark metrics (RE1-OB, 125 cases, 1,681 candidate rows)

### Unsupervised baselines — Primary: ALL observed entities (mean pool = 13.45)
| Model | Acc@1 (95% Wilson CI) | Acc@3 (95% Wilson CI) | MRR (95% Bootstrap CI) | NDCG@3 | NDCG@5 |
|---|---:|---:|---:|---:|---:|
| M0a random uniform | 0.0640 [0.0328, 0.1212] | 0.2000 [0.1393, 0.2786] | 0.2290 [0.1893, 0.2732] | 0.1414 | 0.2161 |
| M0b max raw abs | 0.3040 [0.2302, 0.3895] | 0.4000 [0.3183, 0.4876] | 0.4291 [0.3578, 0.4953] | 0.3541 | 0.4233 |
| M1d IsolationForest | 0.4400 [0.3561, 0.5275] | 0.7520 [0.6695, 0.8194] | 0.6280 [0.5678, 0.6886] | 0.6222 | 0.6972 |
| M1a robust Z (MAD) | 0.4960 [0.4098, 0.5825] | 0.8640 [0.7930, 0.9133] | 0.6894 [0.6332, 0.7452] | 0.7177 | 0.7377 |
| M1b EWMA | 0.5360 [0.4488, 0.6210] | 0.8720 [0.8022, 0.9197] | 0.7176 [0.6646, 0.7675] | 0.7386 | 0.7685 |
| **M1c CUSUM** | **0.7120 [0.6272, 0.7841]** | **0.8960 [0.8302, 0.9382]** | **0.8180 [0.7644, 0.8664]** | **0.8208** | **0.8604** |

- **Secondary infra-filtered diagnostic (mean pool = 11.04):** M1a Acc@1 rises `0.496 -> 0.584`, M1b `0.536 -> 0.616`, M1c `0.712 -> 0.712` (Acc@3 `0.912`, MRR `0.8213`).
- **M1c per-fault breakdown (25 cases each):** `cpu` Acc@1 `1.00`, `disk` `0.96`, `mem` `0.88`, `delay` `0.40`, `loss` `0.32`.
- **Failure analysis (`M1c`, 36/125 misses):** `loss` (17) and `delay` (15) account for `32/36` misses; upstream hubs `ob:checkoutservice` (16) and `ob:frontend` (7) dominate false top-1 winners. `re1ob_productcatalogservice_cpu_3` was NOT a miss.
- **Valid (114) vs Warning (11) diagnostic:** M1c Valid Acc@1 `0.6842` (MRR `0.8004`) vs Warning `1.0000` (small `n=11`, dominated by `cpu`/`disk`).
- **Point-level detection (M1a robust Z > 3.5, root-cause service):** Precision `0.9281`, Recall `0.6211`, F1 `0.7442`, Normal FP rate `0.047637`, Median delay `6.0 s`, p90 `13.0 s`, `125/125` detected (`0` missed).

### Supervised CV — Primary: ALL observed entities (base rate `0.07436`, const Brier `0.068831`)
| Scheme | Model | Acc@1 (95% CI) | Acc@3 | MRR (95% CI) | Brier | BSS | ECE-10 |
|---|---|---:|---:|---:|---:|---:|---:|
| event_grouped (5×25) | M0c freq prior* | 0.000 [0.000, 0.030] | 0.320 | 0.277 | — | — | — |
| event_grouped (5×25) | M4a LogReg (bal) | 0.840 [0.766, 0.894] | 0.960 | 0.898 [0.856, 0.938] | 0.0359 | 0.479 | 0.0438 |
| event_grouped (5×25) | M4b LightGBM (bal) | 0.832 [0.757, 0.887] | 0.928 | 0.893 [0.849, 0.933] | 0.0225 | 0.674 | 0.0172 |
| event_grouped (5×25) | **M4c LogReg Platt** | **0.872 [0.802, 0.920]** | 0.944 | **0.916 [0.876, 0.952]** | **0.0191** | **0.722** | **0.0112** |
| leave_one_fault_out (5×5) | M0c freq prior | 0.200 [0.139, 0.279] | 0.600 | 0.457 | — | — | — |
| leave_one_fault_out (5×5) | M4a LogReg (bal) | 0.744 [0.661, 0.812] | 0.816 | 0.802 [0.740, 0.862] | 0.0424 | 0.384 | 0.0427 |
| leave_one_fault_out (5×5) | M4b LightGBM (bal) | 0.760 [0.678, 0.826] | 0.904 | 0.842 [0.788, 0.892] | 0.0258 | 0.626 | 0.0129 |
| leave_one_fault_out (5×5) | **M4c LogReg Platt** | **0.816 [0.739, 0.874]** | 0.912 | **0.878 [0.829, 0.923]** | 0.0259 | 0.624 | 0.0150 |
| leave_one_service_out (5×5) | M0c freq prior | 0.000 [0.000, 0.030] | 0.000 | 0.179 | — | — | — |
| leave_one_service_out (5×5) | M4a LogReg (bal) | 0.832 [0.757, 0.887] | 0.936 | 0.891 [0.848, 0.933] | 0.0349 | 0.492 | 0.0437 |
| leave_one_service_out (5×5) | M4b LightGBM (bal) | 0.824 [0.748, 0.881] | 0.920 | 0.884 [0.838, 0.927] | 0.0237 | 0.655 | 0.0178 |
| leave_one_service_out (5×5) | **M4c LogReg Platt** | **0.856 [0.784, 0.907]** | 0.944 | **0.907 [0.866, 0.945]** | **0.0212** | **0.692** | 0.0222 |

\* `M0c` scores `0.000` Acc@1 under balanced `event_grouped` folds because holding out a `(service, fault)` group lowers that service's training-fold count relative to unheld services.

- Cross-system generalisation (E10), logs (E2), traces (E3), multimodal fusion (E4/E5), topology graph (E6), RAG (E7), and verification (E8/E9): **`NOT_MEASURED`**.

## GPU/CPU/RAM/disk measurements
- **Device:** CPU only (`gpu_used: false`); GPU RTX 3060 Laptop GPU idle (`1,845 MiB used / 4,150 MiB free / 6,144 MiB total`, 55.4 °C, 15.8 W).
- **Host RAM:** `15.25 GiB` total / `1.81 GiB` free at session check (previous run observed PID working set ~540 MB).
- **Process RSS helper:** returned `None` on Win32 (`GetProcessMemoryInfo` needs explicit `argtypes`/`restype` or `K32GetProcessMemoryInfo` — logged as minor defect).
- **Evaluation runtime:** `361.18 s` (5.9 min for 125 cases + 3×5 CV + bootstrap CIs + artefact fits).
- **Disk:** RE1-OB raw `30.67 MiB`, processed `83.11 MiB`, free C: `~277 GiB`.

## Security considerations
- Path traversal containment enforced across downloader/preprocessor/runner; HF telemetry disabled; SHA-256 checksums recorded for raw files, processed tables, splits, features, lockfile, and model artefacts.
- `.gitignore` verified to exclude `.env`, raw/interim/processed datasets, quarantine outputs, and `artifacts/`.
- No remote LLM calls, no secrets, no production mutation tools.

## Known failures and limitations
1. RE1-OB is metric-only (single system); cross-system generalisation (RE1-SS, RE1-TT) is `NOT_MEASURED`.
2. Upstream `re1ob_productcatalogservice_cpu_3` has 40.76% missingness + 63 s Sock Shop residue; `re1ob_cartservice_disk_3` has ephemeral `frontend-check_mem`.
3. `M1c_cusum` struggles on network `delay` (`0.40`) and `loss` (`0.32`) because upstream callers (`checkoutservice`, `frontend`) absorb symptom propagation.
4. `scikit-learn 1.10` logs `FutureWarning` for `LogisticRegression(C=...)` (deprecated in favour of `alpha=1/C`).
5. `_process_memory_mib()` returned `None` on Windows; fix `argtypes`/`restype` in next patch.
6. Files remain uncommitted in Git (first commit ready when requested).

## Acceptance criteria status
- [x] Hardware and environment facts verified (`hardware_capability_report.md`)
- [x] Research audit, framework matrix, dataset feasibility, threat model, ADRs, data flow, troubleshooting complete
- [x] Clean locked `uv` environment + `ruff`, `mypy --strict`, `pytest` (18/18 incl. integration) passing
- [x] Revision-pinned RE1-OB ingested with SHA-256 manifests, zero silent drops, canonical Parquet, grouped split manifest
- [x] Leakage-free M0/M1/M4 baselines evaluated with CIs, calibration (Brier/BSS/ECE), failure analysis, and §9.8 artefact manifest
- [ ] Cross-system metrics holdout (RE1-SS, RE1-TT — E10)
- [ ] M2 logs, M3 traces, topology graph, M5 multimodal fusion (RE2-OB)
- [ ] Phase 7 RAG / Phase 8 LangGraph + verifier / Phase 9 FastAPI / Phase 10 UI

## Next milestone
**Milestone 2 (Cross-System Metrics Holdout E10 + RE2-OB Multimodal Ingestion & M2/M3 Baselines):**
1. Fix Win32 `_process_memory_mib()` and `LogisticRegression(alpha=...)` warning.
2. Ingest `RE1-SS` + `RE1-TT` (~84.5 MiB) for true **cross-system holdout (E10)** testing.
3. Ingest a bounded subset of `RE2-OB` (e.g., 1st repetition or 18–30 cases, ~150–250 MiB, keeping RAM safe!) with canonical `LogRecord`, `TraceSpan`, `ServiceDependency` schemas (including `frontendservice -> frontend` alias normalisation), then build M2 (Drain3 + TF-IDF/LogReg + LightGBM) and M3 (trace critical-path/latency/error + edge graph features).
