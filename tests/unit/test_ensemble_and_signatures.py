from pathlib import Path

import pandas as pd

from opsweave.api.service import OpsWeaveBackendService
from opsweave.fusion.ensemble import compute_unsupervised_modality_weights
from opsweave.persistence.database import create_db_engine, init_schema, make_session_factory
from opsweave.retrieval.historical import extract_unsupervised_anomaly_signature
from opsweave.retrieval.hybrid import build_runbook_index


def test_modality_weights_are_label_free_and_normalised() -> None:
    df = pd.DataFrame(
        [
            {
                "cusum_max": 2.0,
                "has_logs": 1.0,
                "log_template_jsd": 0.90,
                "log_err_rate_delta": 0.25,
                "has_traces": 0.0,
                "trace_self_p95_log_ratio": 0.0,
                "trace_error_rate_delta": 0.0,
            },
            {
                "cusum_max": 2.0,
                "has_logs": 1.0,
                "log_template_jsd": 0.01,
                "log_err_rate_delta": 0.0,
                "has_traces": 0.0,
                "trace_self_p95_log_ratio": 0.0,
                "trace_error_rate_delta": 0.0,
            },
        ]
    )
    w = compute_unsupervised_modality_weights(df)
    assert abs(sum(w.values()) - 1.0) < 1e-9
    assert w["traces"] == 0.0
    assert w["logs"] > w["metrics"]


def test_anomaly_signature_ignores_label_and_fault_columns() -> None:
    base = pd.DataFrame(
        [
            {
                "candidate_service_id": "ob:a",
                "rz_cpu": 18.0,
                "rz_mem": 1.0,
                "cusum_max": 20.0,
                "has_logs": 1.0,
                "log_template_jsd": 0.02,
                "log_err_rate_delta": 0.0,
                "log_unseen_template_ratio": 0.0,
                "has_traces": 1.0,
                "trace_self_p95_log_ratio": 0.1,
                "trace_error_rate_delta": 0.0,
            }
        ]
    )
    with_labels = base.assign(_label=1, _fault="cpu")
    sig_a = extract_unsupervised_anomaly_signature(base)
    sig_b = extract_unsupervised_anomaly_signature(with_labels)
    assert sig_a == sig_b
    assert "sig_metric_cpu" in sig_a
    assert "sig_metric_extreme" in sig_a


def test_stopwords_reject_quantum_mars_rover_query() -> None:
    idx = build_runbook_index(Path("docs/runbooks"))
    assert idx.search("quantum GPU shader compiler crash on mars rover", top_k=5) == []


def test_service_models_metadata_and_re3ob_seeding(tmp_path: Path) -> None:
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'svc.db').as_posix()}")
    init_schema(engine)
    svc = OpsWeaveBackendService(session_factory=make_session_factory(engine), repo_root=Path("."))
    added = svc.seed_real_incidents()
    if Path("data/processed/rcaeval_re1ob/incidents.parquet").exists():
        assert added >= 465
    if Path("experiments/fusion/re3ob_v1/multimodal_features.parquet").exists():
        assert added >= 495
    items = svc.list_models_and_experiments()
    assert len(items) >= 7
    for item in items:
        assert item["dataset"] is not None, item
        assert item["incident_count"] is not None, item
        assert item["generated_at_utc"] is not None, item
