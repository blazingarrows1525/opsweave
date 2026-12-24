"""Service layer decoupling FastAPI routes from ML artifacts, RAG, graph, and LangGraph."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from opsweave.agents.workflow import build_investigation_graph, compose_report
from opsweave.api.attribution import NativeTreeShapExplainer, render_investigation_markdown
from opsweave.api.formatters import (
    render_discord_embed,
    render_pagerduty_v2,
    render_slack_blocks,
)
from opsweave.common.security import sha256_file
from opsweave.evaluation.agent_eval import _case_signal_input
from opsweave.observability.metrics import AppMetrics
from opsweave.persistence.models import AuditLogRow, FeedbackRow, IncidentRow, InvestigationRow
from opsweave.retrieval.historical import build_historical_incident_chunks
from opsweave.retrieval.hybrid import HybridKnowledgeIndex, build_runbook_index
from opsweave.retrieval.postmortems import (
    build_postmortem_index,
    ingest_postmortem_markdown,
)

REVIEW_PENDING = "REQUIRES_HUMAN_REVIEW"


class ReviewConflictError(RuntimeError):
    """The investigation is not waiting for review, or its paused state is gone."""


class OpsWeaveBackendService:
    """Real-data backed service layer for OpsWeave API v1."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        repo_root: Path = Path("."),
        checkpointer: BaseCheckpointSaver[str] | None = None,
        metrics: AppMetrics | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.checkpointer = checkpointer if checkpointer is not None else MemorySaver()
        self.metrics = metrics if metrics is not None else AppMetrics()
        self._review_lock = threading.Lock()
        self.repo_root = repo_root
        self.runbooks_dir = repo_root / "docs" / "runbooks"
        self.runbook_index: HybridKnowledgeIndex | None = (
            build_runbook_index(self.runbooks_dir) if self.runbooks_dir.exists() else None
        )
        self.postmortems_dir = repo_root / "docs" / "postmortems"
        env_pm = os.getenv("OPSWEAVE_POSTMORTEMS_DIR")
        self.uploaded_postmortems_dir = (
            Path(env_pm) if env_pm else repo_root / "data" / "runtime_postmortems"
        )
        self._postmortem_lock = threading.Lock()
        self._postmortem_index: HybridKnowledgeIndex | None = build_postmortem_index(
            [self.postmortems_dir, self.uploaded_postmortems_dir]
        )
        self._multimodal_df: pd.DataFrame | None = None
        self._edges_df: pd.DataFrame | None = None
        self._historical_index: HybridKnowledgeIndex | None = None
        self._oof_scores: pd.DataFrame | None = None
        self._prod_model_manifest: dict[str, Any] | None = None
        self._dense_runbook_index: Any = None
        self._dense_init_error: str | None = None
        self._load_real_feature_tables()
        self._load_prod_ranker_bundle()
        self._explainer = NativeTreeShapExplainer(repo_root=self.repo_root)
        if os.getenv("OPSWEAVE_ENABLE_DENSE_QDRANT", "false").lower() == "true":
            self._ensure_dense_runbook_index()
        self.workflow = build_investigation_graph(
            runbook_index=self.runbook_index,
            historical_index=self._historical_index,
            checkpointer=self.checkpointer,
        )
        self.metrics.pending_reviews.set_function(self._count_pending_reviews)

    def _count_pending_reviews(self) -> int:
        with self.session_factory() as db:
            stmt = select(func.count()).where(InvestigationRow.status == REVIEW_PENDING)
            return int(db.execute(stmt).scalar_one())

    def _invoke_workflow(self, payload: Any, investigation_id: str) -> dict[str, Any]:
        """Run or resume the graph. Returns the report, marked pending if it paused for review."""
        config: Any = {"configurable": {"thread_id": investigation_id}}
        out = self.workflow.invoke(payload, config=config)
        if "__interrupt__" in out:
            report = compose_report(out).model_dump(mode="json")
            report["status"] = REVIEW_PENDING
        else:
            report = dict(out["report"])
            # Finished runs live in the investigations table; keep only paused checkpoints.
            self.checkpointer.delete_thread(investigation_id)
            self.metrics.observe_nodes(report["node_timings"])
            if any(
                str(w).startswith("Cross-modality leader disagreement (advisory")
                for w in report.get("data_quality_warnings", [])
            ):
                self.metrics.advisory_disagreements.inc()
        self.metrics.investigations.labels(status=str(report["status"])).inc()
        return report

    def _load_prod_ranker_bundle(self) -> None:
        pref = os.getenv("OPSWEAVE_MODEL_BUNDLE", "auto").strip()
        if pref == "auto":
            candidates: tuple[str, ...] = ("m5_prod_v4", "m5_prod_v3", "m5_prod_v2", "m5_prod_v1")
        elif "/" in pref or "\\" in pref or ".." in pref:
            candidates = ()
        else:
            candidates = (pref,)
        for name in candidates:
            bundle_dir = self.repo_root / "artifacts" / name
            oof_p = bundle_dir / "oof_predictions.parquet"
            man_p = bundle_dir / "manifest.json"
            if not (oof_p.exists() and man_p.exists()):
                continue
            try:
                self._oof_scores = pd.read_parquet(oof_p)
                self._prod_model_manifest = json.loads(man_p.read_text(encoding="utf-8"))
                return
            except Exception:
                self._oof_scores = None
                self._prod_model_manifest = None

    def _ensure_dense_runbook_index(self) -> Any:
        if self._dense_runbook_index is not None:
            return self._dense_runbook_index
        if self.runbook_index is None:
            self._dense_init_error = "runbook_index_unavailable"
            return None
        try:
            from opsweave.retrieval.dense_qdrant import DenseQdrantIndex

            chunks = list(self.runbook_index.chunks)
            with self._postmortem_lock:
                if self._postmortem_index is not None:
                    chunks.extend(self._postmortem_index.chunks)
            self._dense_runbook_index = DenseQdrantIndex(
                chunks,
                collection_name="opsweave_api_knowledge",
                storage_path=":memory:",
                device="cpu",
            )
            self._dense_init_error = None
            return self._dense_runbook_index
        except Exception as exc:
            self._dense_init_error = f"{type(exc).__name__}: {exc}"
            return None

    def _load_real_feature_tables(self) -> None:
        feat_frames: list[pd.DataFrame] = []
        edge_frames: list[pd.DataFrame] = []
        all_chunks = []
        loaded_re2 = False
        for rel in (
            "experiments/fusion/re2ob_full_v1",
            "experiments/fusion/re2ob_rep1_v1",
            "experiments/fusion/re2ss_full_v1",
            "experiments/fusion/re2tt_full_v1",
            "experiments/fusion/re3ob_v1",
            "experiments/fusion/re3ss_v1",
            "experiments/fusion/re3tt_v1",
        ):
            if rel == "experiments/fusion/re2ob_rep1_v1" and loaded_re2:
                continue
            base = self.repo_root / rel
            feat_p = base / "multimodal_features.parquet"
            edge_p = base / "observed_edges.parquet"
            if not feat_p.exists():
                continue
            if rel == "experiments/fusion/re2ob_full_v1":
                loaded_re2 = True
            fdf = pd.read_parquet(feat_p)
            feat_frames.append(fdf)
            if edge_p.exists():
                edge_frames.append(pd.read_parquet(edge_p))
            ids = set(fdf["incident_id"].astype(str).unique().tolist())
            all_chunks.extend(
                build_historical_incident_chunks(
                    fdf, allowed_incident_ids=ids, dataset_version=base.name
                )
            )
        if feat_frames:
            from opsweave.fusion.invariant_ranker import add_invariant_relative_features

            self._multimodal_df = add_invariant_relative_features(
                pd.concat(feat_frames, ignore_index=True)
            )
            self._edges_df = (
                pd.concat(edge_frames, ignore_index=True) if edge_frames else pd.DataFrame()
            )
            self._historical_index = HybridKnowledgeIndex(all_chunks)

    def seed_real_incidents(self) -> int:
        """Idempotently populate incidents table from processed real benchmark manifests."""
        added = 0
        with self.session_factory() as db:
            for suite_dir in (
                "data/processed/rcaeval_re1ob",
                "data/processed/rcaeval_re1ss",
                "data/processed/rcaeval_re1tt",
            ):
                p = self.repo_root / suite_dir / "incidents.parquet"
                if not p.exists():
                    continue
                inc_df = pd.read_parquet(p)
                for r in inc_df.to_dict(orient="records"):
                    inc_id = str(r["incident_id"])
                    if db.get(IncidentRow, inc_id) is None:
                        db.add(
                            IncidentRow(
                                incident_id=inc_id,
                                source_dataset=str(r["source_dataset"]),
                                source_case_id=str(r["source_case_id"]),
                                system_id=str(r["system_id"]),
                                environment=str(r.get("environment", "benchmark_rcaeval")),
                                fault_type=(
                                    str(r["fault_type"]) if pd.notna(r["fault_type"]) else None
                                ),
                                ground_truth_service_id=(
                                    str(r["ground_truth_root_cause_service_id"])
                                    if pd.notna(r["ground_truth_root_cause_service_id"])
                                    else None
                                ),
                                available_modalities=list(r["available_modalities"]),
                                metadata_json={
                                    "incident_start_utc": str(r["incident_start_utc"]),
                                    "incident_end_utc": str(r["incident_end_utc"]),
                                    "split_group_event": str(r["split_group_event"]),
                                },
                            )
                        )
                        added += 1
            if self._multimodal_df is not None:
                for inc_id, g in self._multimodal_df.groupby("incident_id", sort=True):
                    inc_str = str(inc_id)
                    if db.get(IncidentRow, inc_str) is not None:
                        continue
                    pos = g[g["_label"] == 1]
                    gt = str(pos["candidate_service_id"].iloc[0]) if not pos.empty else None
                    fault = str(g["_fault"].iloc[0]) if "_fault" in g.columns else None
                    mods = ["metrics"]
                    if "has_logs" in g.columns and float(g["has_logs"].max()) > 0:
                        mods.append("logs")
                    if "has_traces" in g.columns and float(g["has_traces"].max()) > 0:
                        mods.append("traces")
                    src_ds = inc_str.split(":", 1)[0] if ":" in inc_str else "RE2-OB"
                    sys_id = (
                        "ss"
                        if src_ds.endswith("-SS")
                        else ("tt" if src_ds.endswith("-TT") else "ob")
                    )
                    db.add(
                        IncidentRow(
                            incident_id=inc_str,
                            source_dataset=src_ds,
                            source_case_id=inc_str.split(":", 1)[-1],
                            system_id=sys_id,
                            environment="benchmark_rcaeval",
                            fault_type=fault,
                            ground_truth_service_id=gt,
                            available_modalities=mods,
                            metadata_json={"has_multimodal_features": True},
                        )
                    )
                    added += 1
            db.commit()
        if os.getenv("OPSWEAVE_SEED_DEMO_SAMPLES", "false").lower() == "true" or (
            self._multimodal_df is None and added == 0
        ):
            added += self.seed_demo_samples()
        return added

    def seed_demo_samples(self) -> int:
        """Seed bundled synthetic CSV & OTLP quickstart incidents + investigations idempotently."""
        from opsweave.ingestion.generic.adapter import build_signal_input_from_files
        from opsweave.ingestion.generic.otel_adapter import build_signal_input_from_otlp

        added = 0
        # The last field is the service whose fault was written into the synthetic files. It is
        # known by construction and is never taken from the ranker's own answer.
        specs: list[tuple[str, str, str, list[str], dict[str, Any], str]] = []
        q_csv = self.repo_root / "examples" / "quickstart_incident"
        if (q_csv / "metrics.csv").exists():
            specs.append(
                (
                    "DEMO:payment-cpu-001",
                    "quickstart_csv",
                    "shop",
                    ["metrics", "logs", "traces"],
                    build_signal_input_from_files(
                        incident_id="DEMO:payment-cpu-001",
                        metrics_path=q_csv / "metrics.csv",
                        logs_path=q_csv / "logs.jsonl",
                        traces_path=q_csv / "traces.csv",
                        alert_time=1730000240.0,
                        system_id="shop",
                    ),
                    "shop:payment",
                )
            )
        q_otlp = self.repo_root / "examples" / "quickstart_otlp"
        if (q_otlp / "prometheus_range.json").exists():
            specs.append(
                (
                    "DEMO:otlp-orders-001",
                    "quickstart_otlp",
                    "otel",
                    ["metrics", "logs", "traces"],
                    build_signal_input_from_otlp(
                        incident_id="DEMO:otlp-orders-001",
                        prom_path=q_otlp / "prometheus_range.json",
                        spans_path=q_otlp / "otlp_spans.json",
                        logs_path=q_otlp / "otlp_logs.json",
                        alert_time=1730000120.0,
                        system_id="otel",
                    ),
                    "otel:orders",
                )
            )

        with self.session_factory() as db:
            for inc_id, src_ds, sys_id, mods, sig, injected_service in specs:
                if db.get(IncidentRow, inc_id) is None:
                    db.add(
                        IncidentRow(
                            incident_id=inc_id,
                            source_dataset=src_ds,
                            source_case_id=inc_id.split(":", 1)[-1],
                            system_id=sys_id,
                            environment="public_demo",
                            fault_type="latency_cpu_error",
                            ground_truth_service_id=injected_service,
                            available_modalities=mods,
                            metadata_json={"synthetic_quickstart": True},
                        )
                    )
                    added += 1
                inv_id = f"demo-{src_ds}"
                if db.get(InvestigationRow, inv_id) is None:
                    rep = self._invoke_workflow(
                        {
                            "investigation_id": inv_id,
                            "incident_id": inc_id,
                            "system_id": sys_id,
                            "environment": "public_demo",
                            "enable_verifier": True,
                            "signal_summary_input": sig,
                            "sufficiency_policy": {
                                "min_top_score": 0.35,
                                "min_margin": 0.10,
                                "min_modalities": 1,
                            },
                        },
                        inv_id,
                    )
                    ranked = rep.get("ranked_candidates") or []
                    db.add(
                        InvestigationRow(
                            investigation_id=inv_id,
                            incident_id=inc_id,
                            status=str(rep["status"]),
                            abstention_reason=rep.get("abstention_reason"),
                            top_candidate_service_id=(
                                str(ranked[0]["service_id"]) if ranked else None
                            ),
                            top_candidate_score=float(ranked[0]["score"]) if ranked else None,
                            graph_version=str(rep["graph_version"]),
                            provider_name=str(rep["provider_name"]),
                            model_id=str(rep["model_id"]),
                            report_json=rep,
                            idempotency_key=f"seed:{inv_id}",
                        )
                    )
            db.commit()
        return added

    def record_audit(
        self, request_id: str, actor_role: str, action: str, target_id: str | None = None
    ) -> None:
        with self.session_factory() as db:
            db.add(
                AuditLogRow(
                    request_id=request_id,
                    actor_role=actor_role,
                    action=action,
                    target_id=target_id,
                )
            )
            db.commit()

    def list_incidents(
        self,
        *,
        source_dataset: str | None = None,
        system_id: str | None = None,
        fault_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        with self.session_factory() as db:
            stmt = select(IncidentRow)
            cnt_stmt = select(func.count()).select_from(IncidentRow)
            if source_dataset:
                stmt = stmt.where(IncidentRow.source_dataset == source_dataset)
                cnt_stmt = cnt_stmt.where(IncidentRow.source_dataset == source_dataset)
            if system_id:
                stmt = stmt.where(IncidentRow.system_id == system_id)
                cnt_stmt = cnt_stmt.where(IncidentRow.system_id == system_id)
            if fault_type:
                stmt = stmt.where(IncidentRow.fault_type == fault_type)
                cnt_stmt = cnt_stmt.where(IncidentRow.fault_type == fault_type)
            total = int(db.execute(cnt_stmt).scalar_one())
            rows = (
                db.execute(stmt.order_by(IncidentRow.incident_id).offset(offset).limit(limit))
                .scalars()
                .all()
            )
            return [self._serialize_incident(r) for r in rows], total

    def get_incident(self, incident_id: str) -> dict[str, Any] | None:
        with self.session_factory() as db:
            row = db.get(IncidentRow, incident_id)
            return self._serialize_incident(row) if row else None

    def create_incident(self, payload: dict[str, Any]) -> dict[str, Any]:
        inc_id = (
            payload.get("incident_id") or f"{payload['source_dataset']}:{payload['source_case_id']}"
        )
        with self.session_factory() as db:
            existing = db.get(IncidentRow, inc_id)
            if existing is not None:
                return self._serialize_incident(existing)
            row = IncidentRow(
                incident_id=inc_id,
                source_dataset=str(payload["source_dataset"]),
                source_case_id=str(payload["source_case_id"]),
                system_id=str(payload["system_id"]),
                environment=str(payload["environment"]),
                fault_type=payload.get("fault_type"),
                available_modalities=list(payload.get("available_modalities") or ["metrics"]),
                metadata_json=dict(payload.get("metadata_json") or {}),
            )
            db.add(row)
            db.commit()
            db.refresh(row)
            return self._serialize_incident(row)

    def _build_signal_input_for_incident(self, row: IncidentRow) -> dict[str, Any]:
        inc_id = row.incident_id
        if self._multimodal_df is not None:
            g = self._multimodal_df[self._multimodal_df["incident_id"] == inc_id]
            if not g.empty:
                g_copy = g.copy()
                edges = self._edges_df if self._edges_df is not None else pd.DataFrame()
                if self._oof_scores is not None:
                    oof_g = self._oof_scores[self._oof_scores["incident_id"] == inc_id]
                    if not oof_g.empty:
                        use_cols = ["candidate_service_id", "prob_calibrated"]
                        has_conf = "conf_prob_calibrated" in oof_g.columns
                        if has_conf:
                            use_cols.append("conf_prob_calibrated")
                        merged = g_copy.merge(
                            oof_g[use_cols],
                            on="candidate_service_id",
                            how="left",
                        )
                        if merged["prob_calibrated"].notna().all():
                            man = self._prod_model_manifest or {}
                            model_ver = str(man.get("model_version", "M5C_tri_blend_oof_v1"))
                            sig_out = _case_signal_input(
                                inc_id, merged, edges, "prob_calibrated", model_ver
                            )
                            if has_conf and merged["conf_prob_calibrated"].notna().all():
                                conf_pairs = sorted(
                                    zip(
                                        merged["candidate_service_id"].astype(str).tolist(),
                                        merged["conf_prob_calibrated"].astype("float64").tolist(),
                                        strict=True,
                                    ),
                                    key=lambda x: (-x[1], x[0]),
                                )
                                sig_out["confidence_candidates"] = conf_pairs
                                raw_cthr = man.get("recommended_conf_min_top_score")
                                if isinstance(raw_cthr, (int, float)) and not isinstance(
                                    raw_cthr, bool
                                ):
                                    sig_out["min_confidence_score"] = float(raw_cthr)
                            return sig_out
                if {"log_template_jsd", "log_norm_count", "log_fault_count"} <= set(g_copy.columns):
                    ok_jsd = (g_copy["log_norm_count"] >= 10) & (g_copy["log_fault_count"] >= 10)
                    g_copy["log_template_jsd"] = g_copy["log_template_jsd"].where(ok_jsd, 0.0)
                cmax = max(float(g_copy["cusum_max"].max()), 1e-6)
                jmax = (
                    max(float(g_copy["log_template_jsd"].max()), 1e-6)
                    if "log_template_jsd" in g_copy.columns
                    else 1.0
                )
                tmax = (
                    max(float(g_copy["trace_self_p95_log_ratio"].clip(lower=0).max()), 1e-6)
                    if "trace_self_p95_log_ratio" in g_copy.columns
                    else 1.0
                )
                l_term = (
                    g_copy["log_template_jsd"] / jmax
                    if "log_template_jsd" in g_copy.columns
                    else 0.0
                )
                t_term = (
                    g_copy["trace_self_p95_log_ratio"].clip(lower=0) / tmax
                    if "trace_self_p95_log_ratio" in g_copy.columns
                    else 0.0
                )
                g_copy["blend_score"] = (
                    0.50 * (g_copy["cusum_max"] / cmax) + 0.25 * l_term + 0.25 * t_term
                )
                return _case_signal_input(
                    inc_id,
                    g_copy,
                    edges,
                    "blend_score",
                    "unsupervised_multimodal_blend_v2_jsd_min10",
                )

        re1_map = {
            "RE1-OB": "experiments/metrics/re1ob_m0_m1_v1/candidate_features.parquet",
            "RE1-SS": "experiments/metrics/re1ss_m0_m1_v1/candidate_features.parquet",
            "RE1-TT": "experiments/metrics/re1tt_m0_m1_v1/candidate_features.parquet",
        }
        rel = re1_map.get(row.source_dataset)
        if rel and (self.repo_root / rel).exists():
            fdf = pd.read_parquet(self.repo_root / rel)
            g = fdf[fdf["incident_id"] == inc_id].copy()
            if not g.empty:
                cmax = max(float(g["cusum_max"].max()), 1e-6)
                g["cusum_norm"] = g["cusum_max"] / cmax
                return _case_signal_input(inc_id, g, pd.DataFrame(), "cusum_norm", "M1c_cusum_norm")

        return {"available_modalities": [], "ranked_candidates": []}

    def run_investigation(
        self,
        incident_id: str,
        *,
        idempotency_key: str | None = None,
        enable_verifier: bool = True,
        require_human_review: bool = False,
        min_top_score: float = 0.35,
        min_margin: float = 0.10,
        min_modalities: int = 1,
    ) -> dict[str, Any] | None:
        with self.session_factory() as db:
            if idempotency_key:
                prev = db.execute(
                    select(InvestigationRow).where(
                        InvestigationRow.idempotency_key == idempotency_key
                    )
                ).scalar_one_or_none()
                if prev is not None:
                    return dict(prev.report_json)
            row = db.get(IncidentRow, incident_id)
            if row is None:
                return None

            inv_id = f"inv-{uuid.uuid4().hex[:12]}"
            sig = self._build_signal_input_for_incident(row)
            meta = row.metadata_json or {}
            report = self._invoke_workflow(
                {
                    "investigation_id": inv_id,
                    "incident_id": row.incident_id,
                    "system_id": row.system_id,
                    "environment": row.environment,
                    "time_window": {
                        "start_utc": meta.get("incident_start_utc"),
                        "end_utc": meta.get("incident_end_utc"),
                    },
                    "enable_verifier": enable_verifier,
                    "require_human_review": require_human_review,
                    "signal_summary_input": sig,
                    "sufficiency_policy": {
                        "min_top_score": min_top_score,
                        "min_margin": min_margin,
                        "min_modalities": min_modalities,
                    },
                },
                inv_id,
            )
            ranked = report.get("ranked_candidates") or []
            db.add(
                InvestigationRow(
                    investigation_id=inv_id,
                    incident_id=row.incident_id,
                    status=str(report["status"]),
                    abstention_reason=report.get("abstention_reason"),
                    top_candidate_service_id=str(ranked[0]["service_id"]) if ranked else None,
                    top_candidate_score=float(ranked[0]["score"]) if ranked else None,
                    graph_version=str(report["graph_version"]),
                    provider_name=str(report["provider_name"]),
                    model_id=str(report["model_id"]),
                    report_json=report,
                    idempotency_key=idempotency_key,
                )
            )
            db.commit()
            return report

    def investigate_uploaded_telemetry(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Parse inline CSV/JSONL or OTLP/Prometheus data, persist incident, and investigate."""
        from opsweave.ingestion.generic.adapter import build_signal_input_from_files
        from opsweave.ingestion.generic.otel_adapter import build_signal_input_from_otlp

        fmt = str(payload.get("format", "tabular"))
        case_id = str(payload["source_case_id"])
        sys_id = str(payload.get("system_id", "custom"))
        inc_id = f"upload:{sys_id}:{case_id}"
        idempotency_key = payload.get("idempotency_key")

        with self.session_factory() as db:
            if idempotency_key:
                prev = db.execute(
                    select(InvestigationRow).where(
                        InvestigationRow.idempotency_key == idempotency_key
                    )
                ).scalar_one_or_none()
                if prev is not None:
                    prev_inc = db.get(IncidentRow, prev.incident_id)
                    return {
                        "incident": self._serialize_incident(prev_inc) if prev_inc else None,
                        "investigation": dict(prev.report_json),
                    }

        with tempfile.TemporaryDirectory(prefix="opsweave_api_upload_") as tmp:
            tdir = Path(tmp)
            if fmt == "tabular":
                m_csv = payload.get("metrics_csv")
                if not m_csv or not str(m_csv).strip():
                    msg = "tabular uploads require non-empty metrics_csv"
                    raise ValueError(msg)
                m_path = tdir / "metrics.csv"
                m_path.write_text(str(m_csv), encoding="utf-8")
                l_path: Path | None = None
                if payload.get("logs_jsonl") and str(payload["logs_jsonl"]).strip():
                    l_path = tdir / "logs.jsonl"
                    l_path.write_text(str(payload["logs_jsonl"]), encoding="utf-8")
                t_path: Path | None = None
                if payload.get("traces_csv") and str(payload["traces_csv"]).strip():
                    t_path = tdir / "traces.csv"
                    t_path.write_text(str(payload["traces_csv"]), encoding="utf-8")
                sig = build_signal_input_from_files(
                    incident_id=inc_id,
                    metrics_path=m_path,
                    logs_path=l_path,
                    traces_path=t_path,
                    alert_time=payload.get("alert_time"),
                    system_id=sys_id,
                )
            elif fmt == "otlp":
                prom_p: Path | None = None
                spans_p: Path | None = None
                logs_p: Path | None = None
                if payload.get("prometheus_json") is not None:
                    prom_p = tdir / "prometheus_range.json"
                    prom_p.write_text(json.dumps(payload["prometheus_json"]), encoding="utf-8")
                if payload.get("otlp_spans_json") is not None:
                    spans_p = tdir / "otlp_spans.json"
                    spans_p.write_text(json.dumps(payload["otlp_spans_json"]), encoding="utf-8")
                if payload.get("otlp_logs_json") is not None:
                    logs_p = tdir / "otlp_logs.json"
                    logs_p.write_text(json.dumps(payload["otlp_logs_json"]), encoding="utf-8")
                if not any((prom_p, spans_p, logs_p)):
                    msg = (
                        "otlp uploads require at least one of "
                        "prometheus_json, otlp_spans_json, otlp_logs_json"
                    )
                    raise ValueError(msg)
                sig = build_signal_input_from_otlp(
                    incident_id=inc_id,
                    prom_path=prom_p,
                    spans_path=spans_p,
                    logs_path=logs_p,
                    alert_time=payload.get("alert_time"),
                    system_id=sys_id,
                )
            else:
                msg = f"Unsupported upload format: {fmt}"
                raise ValueError(msg)

        mods = list(sig.get("available_modalities") or [])
        with self.session_factory() as db:
            inc_row = db.get(IncidentRow, inc_id)
            if inc_row is None:
                try:
                    with db.begin_nested():
                        inc_row = IncidentRow(
                            incident_id=inc_id,
                            source_dataset=f"api_upload_{fmt}",
                            source_case_id=case_id,
                            system_id=sys_id,
                            environment=str(payload.get("environment", "api_upload")),
                            fault_type=None,
                            available_modalities=mods,
                            metadata_json={"uploaded_via_api": True, "format": fmt},
                        )
                        db.add(inc_row)
                        db.flush()
                except IntegrityError:
                    inc_row = db.get(IncidentRow, inc_id)
                    if inc_row is None:
                        raise
            inv_id = f"inv-{uuid.uuid4().hex[:12]}"
            report = self._invoke_workflow(
                {
                    "investigation_id": inv_id,
                    "incident_id": inc_row.incident_id,
                    "system_id": inc_row.system_id,
                    "environment": inc_row.environment,
                    "enable_verifier": bool(payload.get("enable_verifier", True)),
                    "require_human_review": bool(payload.get("require_human_review", False)),
                    "signal_summary_input": sig,
                    "sufficiency_policy": {
                        "min_top_score": float(payload.get("min_top_score", 0.35)),
                        "min_margin": float(payload.get("min_margin", 0.10)),
                        "min_modalities": int(payload.get("min_modalities", 1)),
                    },
                },
                inv_id,
            )
            ranked = report.get("ranked_candidates") or []
            db.add(
                InvestigationRow(
                    investigation_id=inv_id,
                    incident_id=inc_row.incident_id,
                    status=str(report["status"]),
                    abstention_reason=report.get("abstention_reason"),
                    top_candidate_service_id=str(ranked[0]["service_id"]) if ranked else None,
                    top_candidate_score=float(ranked[0]["score"]) if ranked else None,
                    graph_version=str(report["graph_version"]),
                    provider_name=str(report["provider_name"]),
                    model_id=str(report["model_id"]),
                    report_json=report,
                    idempotency_key=idempotency_key,
                )
            )
            db.commit()
            db.refresh(inc_row)
            return {
                "incident": self._serialize_incident(inc_row),
                "investigation": report,
            }

    def purge_expired_investigations(
        self,
        *,
        older_than_days: int = 30,
        dry_run: bool = True,
        include_pending_reviews: bool = False,
    ) -> dict[str, Any]:
        """Count or delete stored investigations older than ``older_than_days``."""
        cutoff = datetime.now(tz=UTC) - timedelta(days=older_than_days)
        with self.session_factory() as db:
            stmt = select(InvestigationRow.investigation_id).where(
                InvestigationRow.created_at_utc < cutoff
            )
            if not include_pending_reviews:
                stmt = stmt.where(InvestigationRow.status != REVIEW_PENDING)
            ids = list(db.execute(stmt).scalars().all())
            if not dry_run and ids:
                db.execute(delete(FeedbackRow).where(FeedbackRow.investigation_id.in_(ids)))
                db.execute(
                    delete(InvestigationRow).where(InvestigationRow.investigation_id.in_(ids))
                )
                db.commit()
                for inv_id in ids:
                    self.checkpointer.delete_thread(inv_id)
            return {
                "dry_run": dry_run,
                "older_than_days": older_than_days,
                "cutoff_utc": cutoff.isoformat(),
                "matched_count": len(ids),
                "deleted_count": 0 if dry_run else len(ids),
                "investigation_ids": ids[:100],
            }

    def review_investigation(
        self, investigation_id: str, *, approved: bool, notes: str
    ) -> dict[str, Any] | None:
        """Resume a paused investigation with the analyst's decision."""
        with self._review_lock, self.session_factory() as db:
            row = db.get(InvestigationRow, investigation_id)
            if row is None:
                return None
            if row.status != REVIEW_PENDING:
                raise ReviewConflictError(f"Investigation is not awaiting review: {row.status}")
            config: Any = {"configurable": {"thread_id": investigation_id}}
            if not self.workflow.get_state(config).next:
                raise ReviewConflictError(
                    "The paused workflow state is no longer available; run a new investigation."
                )
            report = self._invoke_workflow(
                Command(resume={"approved": approved, "notes": notes}), investigation_id
            )
            row.report_json = report
            row.status = str(report["status"])
            row.abstention_reason = report.get("abstention_reason")
            db.commit()
            self.metrics.reviews.labels(decision="approve" if approved else "reject").inc()
            return report

    def list_investigations(
        self, limit: int = 25, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        with self.session_factory() as db:
            total = int(db.execute(select(func.count()).select_from(InvestigationRow)).scalar_one())
            rows = (
                db.execute(
                    select(InvestigationRow)
                    .order_by(InvestigationRow.created_at_utc.desc())
                    .offset(offset)
                    .limit(limit)
                )
                .scalars()
                .all()
            )
            return [
                {
                    "investigation_id": r.investigation_id,
                    "incident_id": r.incident_id,
                    "status": r.status,
                    "top_candidate_service_id": r.top_candidate_service_id,
                    "top_candidate_score": r.top_candidate_score,
                    "graph_version": r.graph_version,
                    "model_id": r.model_id,
                    "created_at_utc": r.created_at_utc.isoformat(),
                }
                for r in rows
            ], total

    def get_investigation(self, investigation_id: str) -> dict[str, Any] | None:
        with self.session_factory() as db:
            row = db.get(InvestigationRow, investigation_id)
            return dict(row.report_json) if row else None

    def get_investigation_attribution(
        self, investigation_id: str, *, service_id: str | None = None
    ) -> dict[str, Any] | None:
        rep = self.get_investigation(investigation_id)
        if rep is None:
            return None
        ranked = rep.get("ranked_candidates") or []
        conformal = self._explainer.conformal_shortlist(ranked)
        target_svc = service_id or (str(ranked[0]["service_id"]) if ranked else None)
        treeshap: dict[str, Any] = {"available": False, "reason": "No ranked candidate."}
        if target_svc is not None and self._multimodal_df is not None:
            inc_df = self._multimodal_df[self._multimodal_df["incident_id"] == rep["incident_id"]]
            if not inc_df.empty:
                treeshap = self._explainer.explain_service_row(inc_df, target_svc)
            else:
                treeshap = {"available": False, "reason": "Incident lacks multimodal E6 features."}
        return {
            "investigation_id": investigation_id,
            "incident_id": rep["incident_id"],
            "conformal": conformal,
            "treeshap": treeshap,
        }

    def export_investigation(
        self, investigation_id: str, *, fmt: str = "markdown"
    ) -> tuple[str, str] | None:
        rep = self.get_investigation(investigation_id)
        if rep is None:
            return None
        if fmt == "json":
            return json.dumps(rep, indent=2) + "\n", "application/json"
        attr = self.get_investigation_attribution(investigation_id)
        if fmt == "slack":
            return json.dumps(render_slack_blocks(rep, attr), indent=2) + "\n", "application/json"
        if fmt == "discord":
            return json.dumps(render_discord_embed(rep, attr), indent=2) + "\n", "application/json"
        if fmt == "pagerduty":
            return json.dumps(render_pagerduty_v2(rep, attr), indent=2) + "\n", "application/json"
        return render_investigation_markdown(rep, attr), "text/markdown; charset=utf-8"

    def get_drift_report(self) -> dict[str, Any] | None:
        p = (
            self.repo_root
            / "experiments"
            / "evaluation"
            / "m6_conformal_ppr_drift_v1"
            / "results.json"
        )
        if not p.exists():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        return {
            "experiment_id": data.get("experiment_id"),
            "generated_at_utc": data.get("generated_at_utc"),
            "drift": data.get("M6C_re2_to_re3_feature_drift"),
            "error_audit": data.get("error_audit_m5c_tri_blend"),
        }

    @staticmethod
    def _extract_experiment_meta(data: dict[str, Any], path: Path) -> dict[str, Any]:
        raw_ext = data.get("extraction_meta")
        ext: dict[str, Any] = raw_ext if isinstance(raw_ext, dict) else {}
        raw_re3 = data.get("re3_meta")
        re3m: dict[str, Any] = raw_re3 if isinstance(raw_re3, dict) else {}
        systems = data.get("systems")
        folder_label = path.parent.name.upper()
        dataset = (
            data.get("source_dataset")
            or data.get("dataset_name")
            or ext.get("dataset_name")
            or re3m.get("dataset_name")
            or (",".join(str(s) for s in systems) if isinstance(systems, list) else None)
            or (
                Path(str(data["source_features_path"])).parent.name.upper()
                if data.get("source_features_path")
                else None
            )
            or folder_label
        )
        e7_meta = data.get("E7_historical_retrieval_logo")
        loso_cnt = None
        loso = data.get("leave_one_system_out")
        if isinstance(loso, dict):
            vals = []
            for hv in loso.values():
                if isinstance(hv, dict) and hv:
                    first_m = next(iter(hv.values()))
                    if isinstance(first_m, dict) and isinstance(first_m.get("overall"), dict):
                        nc = first_m["overall"].get("n_cases")
                        if isinstance(nc, (int, float)):
                            vals.append(int(nc))
            if vals:
                loso_cnt = sum(vals)
        inc_cnt = (
            data.get("incident_count")
            or ext.get("case_count")
            or ext.get("n_cases")
            or re3m.get("case_count")
            or re3m.get("n_cases")
            or (e7_meta.get("n_cases") if isinstance(e7_meta, dict) else None)
            or loso_cnt
        )
        gen_ts = (
            data.get("generated_at_utc")
            or ext.get("extracted_at_utc")
            or ext.get("generated_at_utc")
            or re3m.get("extracted_at_utc")
            or re3m.get("generated_at_utc")
        )
        return {
            "model_id": str(data.get("experiment_id", path.parent.name)),
            "path": path.name,
            "generated_at_utc": gen_ts,
            "dataset": dataset,
            "incident_count": int(inc_cnt) if isinstance(inc_cnt, (int, float)) else None,
            "runtime_seconds": (
                data.get("runtime_seconds")
                or ext.get("extract_seconds")
                or re3m.get("extract_seconds")
            ),
        }

    def list_models_and_experiments(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        exp_root = self.repo_root / "experiments"
        if not exp_root.exists():
            return out
        for p in sorted(
            [*exp_root.rglob("results.json"), *exp_root.rglob("ood_transfer_results.json")]
        ):
            data = json.loads(p.read_text(encoding="utf-8"))
            meta = self._extract_experiment_meta(data, p)
            if meta["model_id"] in seen_ids:
                continue
            seen_ids.add(meta["model_id"])
            meta["path"] = p.relative_to(self.repo_root).as_posix()
            meta["sha256"] = sha256_file(p)
            out.append(meta)
        return out

    def get_model_metrics(self, model_id: str) -> dict[str, Any] | None:
        exp_root = self.repo_root / "experiments"
        for p in sorted(
            [*exp_root.rglob("results.json"), *exp_root.rglob("ood_transfer_results.json")]
        ):
            data = json.loads(p.read_text(encoding="utf-8"))
            eid = str(data.get("experiment_id", p.parent.name))
            if eid == model_id or p.parent.name == model_id:
                return dict(data)
        return None

    def create_feedback(self, actor_role: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        with self.session_factory() as db:
            inv = db.get(InvestigationRow, str(payload["investigation_id"]))
            if inv is None:
                return None
            fb = FeedbackRow(
                investigation_id=inv.investigation_id,
                analyst_role=actor_role,
                verdict=str(payload["verdict"]),
                confirmed_service_id=payload.get("confirmed_service_id"),
                notes=str(payload.get("notes", "")),
            )
            db.add(fb)
            db.commit()
            db.refresh(fb)
            return {
                "feedback_id": fb.feedback_id,
                "investigation_id": fb.investigation_id,
                "verdict": fb.verdict,
                "confirmed_service_id": fb.confirmed_service_id,
                "notes": fb.notes,
                "created_at_utc": fb.created_at_utc.isoformat(),
            }

    def search_knowledge(
        self,
        query: str,
        *,
        top_k: int = 5,
        method: str = "rrf_hybrid",
        source_type: str | None = None,
    ) -> list[dict[str, Any]]:
        if method in ("qdrant_dense", "rrf_bm25_qdrant_dense"):
            dense_idx = self._ensure_dense_runbook_index()
            if dense_idx is None:
                msg = (
                    "Optional dense Qdrant retrieval unavailable: "
                    f"{self._dense_init_error or 'missing_optional_deps'}"
                )
                raise RuntimeError(msg)
            from opsweave.retrieval.dense_qdrant import fuse_rrf

            if source_type == "historical_incident":
                return []
            # Calibrated on 51-chunk runbook+postmortem corpus (M18a): 100% unanswerable
            # suppression (8/8 v2, 8/8 v3, 1/1 postmortems) with R@3=1.0000 across all 3.
            dense_hits = dense_idx.search(
                query,
                top_k=max(top_k, 8),
                source_type=source_type,
                min_cosine_score=0.35,
            )
            if not dense_hits:
                return []
            if method == "qdrant_dense":
                return [it.model_dump(mode="json") for it in dense_hits[:top_k]]
            lex_hits = []
            if source_type in (None, "runbook_chunk") and self.runbook_index is not None:
                lex_hits.extend(
                    self.runbook_index.search(
                        query, top_k=max(top_k, 8), method="bm25_lexical", min_bm25_score=0.0
                    )
                )
            if source_type in (None, "postmortem"):
                with self._postmortem_lock:
                    pm_idx = self._postmortem_index
                if pm_idx is not None:
                    lex_hits.extend(
                        pm_idx.search(
                            query,
                            top_k=max(top_k, 8),
                            method="bm25_lexical",
                            source_type="postmortem",
                            min_bm25_score=0.0,
                        )
                    )
            fused = fuse_rrf(lex_hits, dense_hits, top_k=top_k)
            return [it.model_dump(mode="json") for it in fused]

        buckets: list[list[dict[str, Any]]] = []
        if source_type in (None, "runbook_chunk") and self.runbook_index is not None:
            rb_hits = [
                item.model_dump(mode="json")
                for item in self.runbook_index.search(query, top_k=top_k, method=method)
            ]
            if rb_hits:
                buckets.append(rb_hits)
        if source_type in (None, "postmortem"):
            with self._postmortem_lock:
                pm_idx = self._postmortem_index
            if pm_idx is not None:
                pm_hits = [
                    item.model_dump(mode="json")
                    for item in pm_idx.search(
                        query, top_k=top_k, method=method, source_type="postmortem"
                    )
                ]
                if pm_hits:
                    buckets.append(pm_hits)
        if source_type in (None, "historical_incident") and self._historical_index is not None:
            hist_hits = [
                item.model_dump(mode="json")
                for item in self._historical_index.search(query, top_k=top_k, method=method)
            ]
            if hist_hits:
                buckets.append(hist_hits)
        if len(buckets) == 1:
            return buckets[0][:top_k]
        # Round-robin across corpora so runbooks cannot silently truncate postmortems.
        merged: list[dict[str, Any]] = []
        for idx in range(top_k):
            for bucket in buckets:
                if idx < len(bucket):
                    merged.append(bucket[idx])
                    if len(merged) >= top_k:
                        return merged
        return merged

    def ingest_postmortem(self, *, doc_id: str, markdown: str) -> dict[str, Any]:
        with self._postmortem_lock:
            _, receipt = ingest_postmortem_markdown(
                doc_id=doc_id,
                markdown=markdown,
                target_dir=self.uploaded_postmortems_dir,
            )
            self._postmortem_index = build_postmortem_index(
                [self.postmortems_dir, self.uploaded_postmortems_dir]
            )
            if self._dense_runbook_index is not None:
                self._dense_runbook_index.close()
                self._dense_runbook_index = None
            pm_total = self._postmortem_index.chunk_count
        outcome = (
            "quarantined"
            if receipt.indexed_chunks == 0 and receipt.quarantined_chunks > 0
            else "indexed"
        )
        self.metrics.postmortem_ingests.labels(outcome=outcome).inc()
        return {
            "doc_id": receipt.doc_id,
            "integrity_sha256": receipt.integrity_sha256,
            "total_chunks": receipt.total_chunks,
            "indexed_chunks": receipt.indexed_chunks,
            "quarantined_chunks": receipt.quarantined_chunks,
            "redactions_applied": receipt.redactions_applied,
            "trust_level": receipt.trust_level,
            "origin": receipt.origin,
            "postmortem_chunks_total": pm_total,
            "status": outcome,
        }

    def system_status(self) -> dict[str, Any]:
        with self.session_factory() as db:
            inc_cnt = int(db.execute(select(func.count()).select_from(IncidentRow)).scalar_one())
            inv_cnt = int(
                db.execute(select(func.count()).select_from(InvestigationRow)).scalar_one()
            )
            fb_cnt = int(db.execute(select(func.count()).select_from(FeedbackRow)).scalar_one())
        return {
            "status": "ok",
            "timestamp_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
            "incidents_indexed": inc_cnt,
            "investigations_stored": inv_cnt,
            "feedback_entries": fb_cnt,
            "runbook_chunks": self.runbook_index.chunk_count if self.runbook_index else 0,
            "historical_chunks": (
                self._historical_index.chunk_count if self._historical_index else 0
            ),
            "postmortem_chunks": (
                self._postmortem_index.chunk_count if self._postmortem_index else 0
            ),
            "multimodal_features_loaded": self._multimodal_df is not None,
            "prod_ranker_loaded": self._oof_scores is not None,
            "prod_ranker_version": (
                str(self._prod_model_manifest.get("model_version", "M5C_tri_blend_oof_v1"))
                if self._prod_model_manifest is not None
                else "unsupervised_multimodal_blend_v2_jsd_min10"
            ),
            "dense_qdrant_loaded": self._dense_runbook_index is not None,
            "experiments_available": len(self.list_models_and_experiments()),
            "remote_llm_enabled": False,
        }

    @staticmethod
    def _serialize_incident(r: IncidentRow) -> dict[str, Any]:
        return {
            "incident_id": r.incident_id,
            "source_dataset": r.source_dataset,
            "source_case_id": r.source_case_id,
            "system_id": r.system_id,
            "environment": r.environment,
            "fault_type": r.fault_type,
            "ground_truth_service_id": r.ground_truth_service_id,
            "available_modalities": list(r.available_modalities or []),
            "status": r.status,
            "metadata_json": dict(r.metadata_json or {}),
            "created_at_utc": r.created_at_utc.isoformat(),
        }
