# Data Flow Architecture

**Status:** Active for Milestone 1 (metrics-only); logs/traces/graph/RAG/agent stages dashed until implemented.

```mermaid
flowchart TD
    HF["Hugging Face RCAEval
(pinned SHA 8b6c06a7)"] --> DL["downloader.py
(SHA-256 manifest + inventory upsert)"]
    DL --> RAW["data/raw/<dataset>/
(immutable, gitignored)"]
    RAW --> VAL["validator.py
(schema, time unit, NaN/Inf, quarantine)"]
    VAL --> DQ["data/interim/<dataset>/
data_quality_report.json"]
    VAL --> PRE["rcaeval_metrics.py
(UTC MetricPoint long Parquet, Zstd)"]
    PRE --> PROC["data/processed/<dataset>/
incidents + services + metrics_long + lineage"]
    PRE --> SPL["data/manifests/<dataset>_splits.json
(event, fault, service grouped CV)"]
    PROC --> DET["detectors.py (M0/M1)
fit strictly on t < inject_time"]
    SPL --> RUN["runner.py (M0/M1/M4)
LogReg, LightGBM, Platt LogReg"]
    DET --> RUN
    RUN --> EXP["experiments/metrics/<run>/
results.json + candidate_features.parquet"]
    RUN --> ART["artifacts/<run>/
*.joblib + artifact_manifest.json"]
```

## Leakage Boundaries

1. **Temporal boundary:** All unsupervised normalisers (median/MAD, mean/std, IsolationForest) fit strictly on `window_phase == "normal"` (`t < inject_time`).
2. **Label boundary:** `analyze_case_metrics` rejects/ignores all label columns (`ground_truth_root_cause_service_id`, `fault_type`).
3. **Fold boundary:** `StandardScaler`, `LogisticRegression`, `LGBMClassifier`, `CalibratedClassifierCV` (inner `GroupKFold`), and M0c frequency prior fit strictly on training folds. `assert_no_group_overlap` enforces zero group leakage.
4. **Candidate-pool boundary:** Primary metrics rank **all observed entities**, never pre-filtered by benchmark ground-truth service lists.
