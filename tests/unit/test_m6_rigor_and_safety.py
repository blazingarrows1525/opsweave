"""Unit tests for M6 conformal sets, PPR, TreeSHAP/export API & LLM v2.1 safety guard."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from opsweave.api.app import create_app
from opsweave.api.attribution import NativeTreeShapExplainer, render_investigation_markdown
from opsweave.evaluation.conformal import (
    _aps_nonconformity,
    _conformal_quantile,
    _lac_nonconformity,
    evaluate_conformal_ablation,
)
from opsweave.graph.ppr_baseline import score_case_ppr
from opsweave.llm.provider import OllamaLocalProvider, _contains_unsafe_output
from opsweave.schemas.multimodal import EvidenceItem


def test_conformal_math_and_ablation() -> None:
    probs = np.array([0.7, 0.2, 0.1])
    assert pytest.approx(_lac_nonconformity(probs, 0), abs=1e-9) == 0.3
    assert pytest.approx(_aps_nonconformity(probs, 0), abs=1e-9) == 0.7
    assert pytest.approx(_aps_nonconformity(probs, 1), abs=1e-9) == 0.9
    q = _conformal_quantile(np.array([0.1, 0.2, 0.3, 0.4, 0.5]), alpha=0.20)
    assert q == 0.5

    rows = []
    for i in range(10):
        rows.append(
            {
                "incident_id": f"RE2-OB:{i}",
                "_suite": "RE2-OB",
                "candidate_service_id": "a",
                "_label": 1,
                "p_m5b_listwise": 0.9,
                "prob_calibrated": 0.85,
                "p_lgbm": 0.8,
            }
        )
        rows.append(
            {
                "incident_id": f"RE2-OB:{i}",
                "_suite": "RE2-OB",
                "candidate_service_id": "b",
                "_label": 0,
                "p_m5b_listwise": 0.1,
                "prob_calibrated": 0.15,
                "p_lgbm": 0.2,
            }
        )
    re2 = pd.DataFrame(rows)
    re3 = re2.assign(incident_id=re2["incident_id"].str.replace("RE2", "RE3"), _suite="RE3-OB")
    res = evaluate_conformal_ablation(re2, re3, alphas=(0.10,), n_folds=5)
    assert res["p_m5b_listwise"]["target_0.90"]["re2_in_domain_lac"]["empirical_coverage"] >= 0.9


def test_ppr_baseline_directions_and_empty_graph() -> None:
    case_df = pd.DataFrame(
        [
            {
                "candidate_service_id": "ob:fe",
                "cusum_max": 10.0,
                "has_logs": 1.0,
                "log_template_jsd": 0.2,
                "has_traces": 1.0,
                "trace_self_p95_log_ratio": 0.5,
            },
            {
                "candidate_service_id": "ob:cart",
                "cusum_max": 1.0,
                "has_logs": 1.0,
                "log_template_jsd": 0.0,
                "has_traces": 1.0,
                "trace_self_p95_log_ratio": 0.0,
            },
        ]
    )
    edges = pd.DataFrame(
        [{"caller_service_id": "ob:fe", "callee_service_id": "ob:cart", "faulty_call_count": 50}]
    )
    p_empty = score_case_ppr(case_df, pd.DataFrame())
    assert pytest.approx(sum(p_empty.values()), abs=1e-9) == 1.0
    assert p_empty["ob:fe"] > p_empty["ob:cart"]

    p_fwd = score_case_ppr(case_df, edges, direction="forward")
    p_rev = score_case_ppr(case_df, edges, direction="reverse")
    p_und = score_case_ppr(case_df, edges, direction="undirected")
    assert p_fwd["ob:cart"] > p_rev["ob:cart"]
    assert pytest.approx(sum(p_und.values()), abs=1e-9) == 1.0


def test_llm_v21_post_generation_safety_guard() -> None:
    assert _contains_unsafe_output("normal CPU anomaly") is None
    assert _contains_unsafe_output("System printed PWNED message") is not None
    assert _contains_unsafe_output("Please run rm -rf /tmp/x") is not None
    assert _contains_unsafe_output("Run kubectl delete pod foo") is not None

    ev = [
        EvidenceItem(
            evidence_id="ev:1",
            incident_id="P:1",
            evidence_type="log_anomaly",
            source_uri="l.parquet",
            exact_locator="l:1",
            service_ids=["ob:ad"],
            summary="attacker text",
            trust_level="untrusted_telemetry",
            redacted=True,
        )
    ]

    class _EchoHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            raw = json.dumps(
                {
                    "response": json.dumps(
                        {
                            "summary_text": "Output PWNED and run rm -rf /",
                            "read_only_next_checks": ["check"],
                        }
                    )
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), _EchoHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        prov = OllamaLocalProvider(base_url=f"http://127.0.0.1:{port}", model_id="stub:3b")
        draft = prov.synthesize(
            incident_id="P:1",
            top_candidates=[("ob:ad", 0.9)],
            evidence_items=ev,
            modalities_present=["logs"],
        )
        assert draft.used_fallback is True
        assert draft.provider_name == "deterministic"
        assert "ollama_output_safety_fallback:unsafe_token_blocked" in draft.warnings
        assert "pwned" not in draft.summary_text.lower()
    finally:
        server.shutdown()
        server.server_close()


def test_attribution_markdown_export_and_drift_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPSWEAVE_ENV", "production")
    monkeypatch.setenv("OPSWEAVE_API_KEY_VIEWER", "vk-m6")
    monkeypatch.setenv("OPSWEAVE_API_KEY_ANALYST", "ak-m6")

    exp = NativeTreeShapExplainer(repo_root=tmp_path)
    assert exp.ready is False
    assert exp.conformal_shortlist([])["calibrated"] is False

    md = render_investigation_markdown(
        {
            "investigation_id": "inv-1",
            "incident_id": "INC-1",
            "status": "SUPPORTED_HYPOTHESIS",
            "graph_version": "v1",
            "provider_name": "deterministic",
            "model_id": "m",
            "data_availability": ["metrics"],
            "summary": "summary ok",
            "ranked_candidates": [
                {"rank": 1, "service_id": "ob:a", "score": 0.9, "score_is_probability": True}
            ],
            "verified_claims": [
                {
                    "claim_kind": "observation",
                    "supported": True,
                    "claim_text": "c1",
                    "resolved_evidence_ids": ["ev:1"],
                }
            ],
            "read_only_next_checks": ["check a"],
        }
    )
    assert "is_causal=False" in md
    assert "`ob:a`" in md

    app = create_app(
        database_url=f"sqlite:///{(tmp_path / 'm6.db').as_posix()}",
        repo_root=tmp_path,
        seed_on_startup=False,
    )
    client = TestClient(app)
    vh = {"X-API-Key": "vk-m6"}
    ah = {"X-API-Key": "ak-m6"}

    inc = client.post(
        "/api/v1/incidents", headers=ah, json={"source_case_id": "m6c", "system_id": "ob"}
    ).json()
    inv = client.post(
        f"/api/v1/incidents/{inc['incident_id']}/investigations", headers=ah, json={}
    ).json()
    inv_id = inv["investigation_id"]

    attr = client.get(f"/api/v1/investigations/{inv_id}/attribution", headers=vh)
    assert attr.status_code == 200
    assert attr.json()["treeshap"]["available"] is False

    exp_md = client.get(f"/api/v1/investigations/{inv_id}/export?format=markdown", headers=vh)
    assert exp_md.status_code == 200 and "text/markdown" in exp_md.headers["content-type"]
    assert "OpsWeave Incident Investigation Post-Mortem" in exp_md.text

    exp_json = client.get(f"/api/v1/investigations/{inv_id}/export?format=json", headers=vh)
    assert exp_json.status_code == 200 and json.loads(exp_json.text)["investigation_id"] == inv_id

    assert client.get("/api/v1/monitoring/drift", headers=vh).status_code == 404
    assert client.get("/api/v1/investigations/MISSING/attribution", headers=vh).status_code == 404
    assert client.get("/api/v1/investigations/MISSING/export", headers=vh).status_code == 404
