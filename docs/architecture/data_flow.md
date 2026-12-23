# Data Flow — Milestone 1 & Target Pipeline

```mermaid
flowchart TD
    A["HF Hub pinned revision\n(phamquiluan/RCAEval @ 8b6c06a7)"] --> B["scripts/download_datasets.py\nRetry + Timeout + SHA-256"]
    B --> C["data/raw/rcaeval/re1ob/\n(Immutable, gitignored)"]
    B --> M["data/manifests/re1ob_manifest.json\n& dataset_inventory.csv"]
    C --> D["scripts/validate_dataset.py\nSchema, Timestamp, Null, Dup checks"]
    D --> Q["data/interim/quarantine/\n(Invalid records, zero silent drops)"]
    D --> E["scripts/preprocess_telemetry.py\nCanonical Long MetricPoints + IncidentCases"]
    E --> F["data/processed/re1ob/\nParquet + deterministic split_manifest.json"]
    F --> G["scripts/evaluate_model.py\nM0/M1 Detectors + Incident-Grouped Splits"]
    G --> H["experiments/metrics/\nReproducible JSON/CSV + Report"]
```

## Leakage Prevention Invariants

1. `inject_time` is used **only** for defining `normal` (`t < inject_time`) vs `faulty` (`t >= inject_time`) evaluation windows and deriving window labels. Post-onset statistics never enter normal scalers.
2. `root_cause_service` and `fault` are stripped from detector and feature inputs at inference time.
3. Supervised rankers split by group key `re1ob:{service}:{fault}` (all 5 repetitions together), plus leave-one-fault-out and leave-one-service-out diagnostics.
4. Normalisation scalers and supervised models fit strictly inside each training fold.