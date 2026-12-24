"""Unit tests for M20 SchemaKnnShiftGate and m5_prod_v3 bundle selection."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from opsweave.api.service import OpsWeaveBackendService
from opsweave.fusion.shift_gate import SchemaKnnShiftGate
from opsweave.persistence.database import create_db_engine, init_schema, make_session_factory


def _synth_incidents(n_inc: int, *, n_metrics: float, log_norm: float, prefix: str) -> pd.DataFrame:
    rng = np.random.default_rng(42 if prefix == "in" else 99)
    rows = []
    for i in range(n_inc):
        for s in range(6):
            rows.append(
                {
                    "incident_id": f"{prefix}:{i}",
                    "candidate_service_id": f"svc_{s}",
                    "n_metrics": n_metrics + float(rng.normal(0.0, 0.2)),
                    "log_norm_count": log_norm + float(rng.uniform(-5.0, 5.0)),
                    "trace_norm_spans": 100.0 + float(rng.uniform(-2.0, 2.0)),
                    "topo_in_degree": float(s % 3),
                    "topo_out_degree": float((s + 1) % 3),
                    "has_logs": 1.0,
                    "has_traces": 1.0,
                }
            )
    return pd.DataFrame(rows)


def test_schema_knn_shift_gate_detects_shift_and_roundtrips() -> None:
    tr = _synth_incidents(20, n_metrics=10.0, log_norm=500.0, prefix="in")
    ood = _synth_incidents(5, n_metrics=40.0, log_norm=50000.0, prefix="ood")
    gate = SchemaKnnShiftGate.fit(tr, k=5, quantile=0.95)
    meta = gate.to_dict()
    reloaded = SchemaKnnShiftGate.from_arrays(meta, gate.ref_z)

    sc_in = reloaded.score_incidents(tr.iloc[:6])
    sc_ood = reloaded.score_incidents(ood)
    assert sc_in["in:0"][1] is False
    assert all(is_sh for _, is_sh in sc_ood.values())

    out = reloaded.blend_probabilities(
        p_lgbm=np.array([0.8, 0.8]),
        p_platt_lr=np.array([0.2, 0.2]),
        p_listwise=np.array([0.9, 0.9]),
        is_shifted=np.array([False, True]),
    )
    assert np.isclose(out[0], (0.8 + 0.2 + 0.9) / 3.0)
    assert np.isclose(out[1], 0.35 * 0.8 + 0.65 * 0.9)


def test_bundle_selector_prefers_v3_over_v2_and_v1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, ver in (
        ("m5_prod_v1", "M5C_tri_blend_oof_v1"),
        ("m5_prod_v2", "M5C_tri_blend_oof_v2_jsd_min10"),
        ("m5_prod_v3", "M5E_knn_gated_oof_v3_jsd_min10"),
    ):
        d = tmp_path / "artifacts" / name
        d.mkdir(parents=True)
        pd.DataFrame(
            [{"incident_id": "X:1", "candidate_service_id": "x:a", "prob_calibrated": 0.9}]
        ).to_parquet(d / "oof_predictions.parquet", index=False)
        (d / "manifest.json").write_text(json.dumps({"model_version": ver}), encoding="utf-8")

    eng = create_db_engine(f"sqlite:///{(tmp_path / 'b3.db').as_posix()}")
    init_schema(eng)
    sf = make_session_factory(eng)
    monkeypatch.setenv("OPSWEAVE_POSTMORTEMS_DIR", str(tmp_path / "pm"))

    monkeypatch.setenv("OPSWEAVE_MODEL_BUNDLE", "auto")
    svc_auto = OpsWeaveBackendService(session_factory=sf, repo_root=tmp_path)
    assert svc_auto.system_status()["prod_ranker_version"] == "M5E_knn_gated_oof_v3_jsd_min10"

    monkeypatch.setenv("OPSWEAVE_MODEL_BUNDLE", "m5_prod_v2")
    svc_v2 = OpsWeaveBackendService(session_factory=sf, repo_root=tmp_path)
    assert svc_v2.system_status()["prod_ranker_version"] == "M5C_tri_blend_oof_v2_jsd_min10"
    eng.dispose()
