"""Export a compact, read-only static JSON snapshot of tracked metrics & synthetic demo cases.

Allows the public Vercel deployment (https://opsweave-one.vercel.app) to render all 10
Command Centre routes with ZERO raw datasets, ZERO model weights, ZERO secrets, and ZERO
monthly backend hosting cost. When a live FastAPI URL is configured, the frontend calls
FastAPI directly and never uses this snapshot.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from opsweave.api.app import create_app
from opsweave.retrieval.hybrid import build_runbook_index
from opsweave.retrieval.postmortems import load_postmortem_chunks

MODEL_IDS = (
    "phase7_8_eval_v1",
    "exp_e10_cross_system_re1",
    "exp_e12_offline_no_fault_v1",
    "exp_e12_offline_multimodal_no_fault_v1",
    "exp_api_load_smoke_v1",
    "exp_re2ob_full_multimodal_v1",
    "exp_m5a_modality_gated_ensemble_v1",
    "exp_m5b_cross_modal_mlp_v1",
    "exp_m5c_listwise_and_hybrid_v1",
    "exp_dense_qdrant_minilm_rag_v1",
    "exp_m5_prod_oof_serving_bundle_v1",
    "exp_m6_conformal_ppr_drift_audit_v1",
    "exp_m8_gat_multitask_and_wcp_v1",
    "exp_ollama_prompt_ab_and_model_size_v2",
    "exp_m5_prod_oof_serving_bundle_v2",
    "exp_sparse_jsd_ablation_v1",
    "exp_contradiction_calibration_v1",
    "exp_postmortem_rag_v1",
    "exp_m5d_quad_blend_and_lofo_v1",
    "exp_rag_threshold_calibration_v1",
    "exp_m18_dense_postmortem_rag_v1",
    "exp_m18_gat_placebo_and_shift_gating_v1",
    "exp_m19_baseline_schema_shift_gating_v1",
    "exp_m5_prod_oof_serving_bundle_v3",
    "exp_m22_silence_features_v1",
    "exp_m23_upload_scorer_v1",
    "exp_nezha_external_v1",
    "exp_m25_hard_silence_v1",
    "exp_m26_invariant_lambdarank_v1",
    "exp_m27_lambdarank_factorial_v1",
    "exp_m28_decoupled_gate_v1",
    "exp_m5_prod_oof_serving_bundle_v4",
    "exp_m35_evidence_gate_calibration_v1",
)


def main() -> None:
    os.environ["OPSWEAVE_ENV"] = "development"
    os.environ["OPSWEAVE_SEED_DEMO_SAMPLES"] = "true"
    out = Path("frontend/public/demo")
    (out / "model_metrics").mkdir(parents=True, exist_ok=True)
    (out / "investigations").mkdir(parents=True, exist_ok=True)

    # Pure public-repo mode: seed ONLY bundled synthetic CSV/OTLP demo incidents (no raw parquets)
    tmp = Path(tempfile.mkdtemp())
    app = create_app(
        database_url=f"sqlite:///{(tmp / 'demo.db').as_posix()}",
        repo_root=Path("."),
        seed_on_startup=False,
    )
    app.state.service.seed_demo_samples()
    client = TestClient(app)

    status = client.get("/api/v1/system/status").json()
    status["snapshot_mode"] = True
    status["snapshot_version"] = "v0.6.0"
    status["snapshot_generated_at_utc"] = datetime.now(tz=UTC).isoformat().replace("+00:00", "Z")
    status["incidents_indexed"] = 735  # Tracked RCAEval benchmark total (results.json provenance)
    status["demo_incidents_browsable"] = 2
    status["auth_mode"] = "static_release_snapshot"
    status["role"] = "viewer"
    (out / "status.json").write_text(
        json.dumps(status, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    models = client.get("/api/v1/models").json()
    (out / "models.json").write_text(
        json.dumps(models, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    for mid in MODEL_IDS:
        r = client.get(f"/api/v1/models/{mid}/metrics")
        if r.status_code == 200:
            (out / "model_metrics" / f"{mid}.json").write_text(
                json.dumps(r.json(), separators=(",", ":")) + "\n",
                encoding="utf-8",
                newline="\n",
            )

    incidents = client.get("/api/v1/incidents?limit=20").json()
    (out / "incidents.json").write_text(
        json.dumps(incidents, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    invs = client.get("/api/v1/investigations?limit=25").json()
    (out / "investigations.json").write_text(
        json.dumps(invs, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    for item in invs["items"]:
        iid = str(item["investigation_id"])
        rep = client.get(f"/api/v1/investigations/{iid}").json()
        ev = client.get(f"/api/v1/investigations/{iid}/evidence").json()
        topo = client.get(f"/api/v1/investigations/{iid}/topology").json()
        tl = client.get(f"/api/v1/investigations/{iid}/timeline").json()
        attr = client.get(f"/api/v1/investigations/{iid}/attribution").json()
        bundle = {
            "report": rep,
            "evidence": ev,
            "topology": topo,
            "timeline": tl,
            "attribution": attr,
        }
        (out / "investigations" / f"{iid}.json").write_text(
            json.dumps(bundle, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

    drift = client.get("/api/v1/monitoring/drift")
    if drift.status_code == 200:
        (out / "drift.json").write_text(
            json.dumps(drift.json(), separators=(",", ":")) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    rb = build_runbook_index(Path("docs/runbooks"))
    pm_chunks = [
        c
        for c in load_postmortem_chunks([Path("docs/postmortems")])
        if not c.prompt_injection_flagged
    ]
    rb_chunks = [
        {
            "evidence_id": f"ev:{c.chunk_id}",
            "incident_id": "QUERY",
            "evidence_type": "runbook_chunk"
            if c.source_type == "runbook_chunk"
            else "historical_incident",
            "source_uri": c.source_uri,
            "exact_locator": f"{c.doc_id}:{c.section}:L{c.line_start}-L{c.line_end}",
            "service_ids": sorted(c.tags),
            "summary": c.text[:400],
            "structured_facts": {
                "doc_id": c.doc_id,
                "section": c.section,
                "version": c.version,
                "source_type": c.source_type,
                "score_is_truth_probability": False,
            },
            "retrieval_method": "static_snapshot_keyword",
            "trust_level": c.trust_level,
            "redacted": True,
            "integrity_sha256": c.integrity_sha256,
            "_search_text": (c.text + " " + " ".join(sorted(c.tags))).lower(),
        }
        for c in [*rb.chunks, *pm_chunks]
    ]
    (out / "knowledge_chunks.json").write_text(
        json.dumps({"items": rb_chunks}, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    total_bytes = sum(p.stat().st_size for p in out.rglob("*.json"))
    print(f"Exported static demo snapshot to {out} ({total_bytes / 1024:.1f} KiB)")


if __name__ == "__main__":
    main()
