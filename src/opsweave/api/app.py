"""FastAPI v1 application factory with security headers, error envelopes, RBAC, and SSE."""

from __future__ import annotations

import json
import os
import time
import uuid
from collections import defaultdict, deque
from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST
from pydantic import BaseModel, Field

from opsweave.api.auth import AuthPrincipal, require_role, resolve_principal
from opsweave.api.middleware import BodySizeLimitMiddleware
from opsweave.api.schemas import (
    FeedbackCreateRequest,
    IncidentCreateRequest,
    InvestigationCreateRequest,
    PaginatedResponse,
    PostmortemIngestRequest,
    RetentionPurgeRequest,
    ReviewDecisionRequest,
    TelemetryInvestigationRequest,
)
from opsweave.api.service import OpsWeaveBackendService, ReviewConflictError
from opsweave.api.webhooks import (
    WEBHOOK_SIGNATURE_HEADER,
    AlertmanagerWebhookPayload,
    parse_alertmanager_incidents,
    verify_webhook_signature,
)
from opsweave.common.logging import get_logger
from opsweave.connectors.snapshot import TelemetrySnapshot
from opsweave.diff.engine import compare_snapshots
from opsweave.doctor.auditor import audit_snapshot
from opsweave.observability.metrics import AppMetrics
from opsweave.persistence.database import (
    create_db_engine,
    init_schema,
    make_checkpointer,
    make_session_factory,
)
from opsweave.verify.checker import verify_draft_against_snapshots

logger = get_logger(__name__)


class DiffWindowRequest(BaseModel):
    before: TelemetrySnapshot
    after: TelemetrySnapshot
    mode: Literal["balanced", "strict"] = "balanced"
    strict_baseline: bool = False


class VerifyDraftRequest(BaseModel):
    draft: str = Field(min_length=1, max_length=50000)
    before: TelemetrySnapshot
    after: TelemetrySnapshot


class DoctorAuditRequest(BaseModel):
    snapshot: TelemetrySnapshot


def create_app(
    *,
    database_url: str | None = None,
    repo_root: Path | None = None,
    seed_on_startup: bool = True,
) -> FastAPI:
    """Create and configure the OpsWeave FastAPI v1 modular-monolith app."""
    db_url = database_url or os.getenv(
        "OPSWEAVE_DATABASE_URL", "sqlite:///data/interim/opsweave.db"
    )
    root = repo_root or Path(".")
    engine = create_db_engine(db_url)
    init_schema(engine)
    metrics = AppMetrics()
    svc = OpsWeaveBackendService(
        session_factory=make_session_factory(engine),
        repo_root=root,
        checkpointer=make_checkpointer(db_url),
        metrics=metrics,
    )
    if seed_on_startup:
        svc.seed_real_incidents()

    app = FastAPI(
        title="OpsWeave API",
        version="0.6.0",
        description="Evidence-gated multimodal incident intelligence API (read-only).",
    )
    app.state.service = svc

    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=int(os.getenv("OPSWEAVE_MAX_BODY_BYTES", str(1024 * 1024))),
    )

    rate_buckets: dict[str, deque[float]] = defaultdict(deque)
    rate_limit_rpm = int(os.getenv("OPSWEAVE_RATE_LIMIT_RPM", "300"))

    @app.middleware("http")
    async def request_context_and_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Any]],
    ) -> Any:
        req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = req_id
        client_key = request.client.host if request.client else "unknown"
        now = time.monotonic()

        def record(status_code: int) -> None:
            # Route template, not the raw path, keeps label cardinality bounded.
            route = getattr(request.scope.get("route"), "path", "unmatched")
            metrics.http_requests.labels(request.method, route, str(status_code)).inc()
            metrics.http_latency.labels(request.method, route).observe(time.monotonic() - now)

        if len(rate_buckets) > 4096:
            stale = [k for k, dq in rate_buckets.items() if not dq or now - dq[-1] > 60.0]
            for k in stale:
                rate_buckets.pop(k, None)
        q = rate_buckets[client_key]
        while q and now - q[0] > 60.0:
            q.popleft()
        # Liveness probes must keep answering while clients are being limited. Every route
        # that checks a key stays limited, so keys cannot be guessed at full speed.
        exempt = request.url.path == "/api/v1/health"
        if len(q) >= rate_limit_rpm and not exempt:
            record(429)
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limit_exceeded",
                        "message": "Too many requests; retry shortly.",
                        "request_id": req_id,
                    }
                },
            )
        if not exempt:
            q.append(now)

        try:
            response = await call_next(request)
        except Exception:
            record(500)
            raise
        record(response.status_code)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    # Added last, so it is the outermost layer: a browser only shows a page the reason for a
    # refusal (too large, too many requests) if that answer has CORS headers too.
    allowed_origins = [
        o.strip()
        for o in os.getenv(
            "OPSWEAVE_CORS_ORIGINS", "http://127.0.0.1:3000,http://localhost:3000"
        ).split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-API-Key", "Authorization", "X-Request-ID"],
    )

    @app.exception_handler(HTTPException)
    async def http_exc_handler(request: Request, exc: HTTPException) -> JSONResponse:
        req_id = getattr(request.state, "request_id", "unknown")
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": f"http_{exc.status_code}",
                    "message": str(exc.detail),
                    "request_id": req_id,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exc_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Field locations and messages only: the rejected input may hold secrets.
        details = [
            {"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "; ".join(f"{d['field']}: {d['message']}" for d in details[:5]),
                    "request_id": getattr(request.state, "request_id", "unknown"),
                    "details": details,
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exc_handler(request: Request, exc: Exception) -> JSONResponse:
        req_id = getattr(request.state, "request_id", "unknown")
        logger.error("unhandled_exception", request_id=req_id, error_type=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "Internal server error.",
                    "request_id": req_id,
                }
            },
        )

    @app.get("/metrics", include_in_schema=False)
    def prometheus_metrics(
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> PlainTextResponse:
        require_role(principal, "viewer")
        return PlainTextResponse(metrics.render(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": "0.6.0"}

    @app.get("/api/v1/readiness")
    def readiness() -> dict[str, Any]:
        st = svc.system_status()
        return {"ready": True, "incidents_indexed": st["incidents_indexed"]}

    @app.get("/api/v1/system/status")
    def system_status(principal: AuthPrincipal = Depends(resolve_principal)) -> dict[str, Any]:
        require_role(principal, "viewer")
        return {**svc.system_status(), "auth_mode": principal.auth_mode, "role": principal.role}

    @app.get("/api/v1/incidents", response_model=PaginatedResponse)
    def list_incidents(
        source_dataset: str | None = Query(default=None),
        system_id: str | None = Query(default=None),
        fault_type: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> PaginatedResponse:
        require_role(principal, "viewer")
        items, total = svc.list_incidents(
            source_dataset=source_dataset,
            system_id=system_id,
            fault_type=fault_type,
            limit=limit,
            offset=offset,
        )
        return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)

    @app.post("/api/v1/incidents", status_code=status.HTTP_201_CREATED)
    def create_incident(
        body: IncidentCreateRequest,
        request: Request,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "analyst")
        created = svc.create_incident(body.model_dump())
        svc.record_audit(
            request.state.request_id, principal.role, "create_incident", created["incident_id"]
        )
        return created

    @app.get("/api/v1/incidents/{incident_id:path}")
    def get_incident(
        incident_id: str,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        item = svc.get_incident(incident_id)
        if item is None:
            raise HTTPException(status_code=404, detail=f"Incident not found: {incident_id}")
        return item

    @app.post(
        "/api/v1/incidents/{incident_id:path}/investigations",
        status_code=status.HTTP_201_CREATED,
    )
    def trigger_investigation(
        incident_id: str,
        body: InvestigationCreateRequest,
        request: Request,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "analyst")
        report = svc.run_investigation(
            incident_id,
            idempotency_key=body.idempotency_key,
            enable_verifier=body.enable_verifier,
            require_human_review=body.require_human_review,
            min_top_score=body.min_top_score,
            min_margin=body.min_margin,
            min_modalities=body.min_modalities,
        )
        if report is None:
            raise HTTPException(status_code=404, detail=f"Incident not found: {incident_id}")
        svc.record_audit(
            request.state.request_id,
            principal.role,
            "run_investigation",
            report["investigation_id"],
        )
        return report

    @app.post(
        "/api/v1/investigations/from-telemetry",
        status_code=status.HTTP_201_CREATED,
    )
    def investigate_from_telemetry(
        body: TelemetryInvestigationRequest,
        request: Request,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "analyst")
        try:
            result = svc.investigate_uploaded_telemetry(body.model_dump())
        except (ValueError, json.JSONDecodeError, KeyError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid telemetry payload: {exc}",
            ) from exc
        inv = result["investigation"]
        svc.record_audit(
            request.state.request_id,
            principal.role,
            "investigate_from_telemetry",
            str(inv["investigation_id"]),
        )
        return result

    @app.post("/api/v1/admin/retention/purge")
    def admin_retention_purge(
        body: RetentionPurgeRequest,
        request: Request,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "admin")
        out = svc.purge_expired_investigations(
            older_than_days=body.older_than_days,
            dry_run=body.dry_run,
            include_pending_reviews=body.include_pending_reviews,
        )
        count_val = out["matched_count"] if body.dry_run else out["deleted_count"]
        svc.record_audit(
            request.state.request_id,
            principal.role,
            "retention_purge_dry_run" if body.dry_run else "retention_purge_execute",
            f"count={count_val}",
        )
        return out

    @app.get("/api/v1/investigations", response_model=PaginatedResponse)
    def list_investigations(
        limit: int = Query(default=25, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> PaginatedResponse:
        require_role(principal, "viewer")
        items, total = svc.list_investigations(limit=limit, offset=offset)
        return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)

    @app.get("/api/v1/investigations/{investigation_id}")
    def get_investigation(
        investigation_id: str,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        rep = svc.get_investigation(investigation_id)
        if rep is None:
            raise HTTPException(
                status_code=404, detail=f"Investigation not found: {investigation_id}"
            )
        return rep

    @app.post("/api/v1/investigations/{investigation_id}/review")
    def review_investigation(
        investigation_id: str,
        body: ReviewDecisionRequest,
        request: Request,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "analyst")
        try:
            report = svc.review_investigation(
                investigation_id, approved=body.decision == "approve", notes=body.notes
            )
        except ReviewConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if report is None:
            raise HTTPException(
                status_code=404, detail=f"Investigation not found: {investigation_id}"
            )
        svc.record_audit(
            request.state.request_id,
            principal.role,
            f"review_{body.decision}",
            investigation_id,
        )
        return report

    @app.get("/api/v1/investigations/{investigation_id}/events")
    async def investigation_events(
        investigation_id: str,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> StreamingResponse:
        require_role(principal, "viewer")
        rep = svc.get_investigation(investigation_id)
        if rep is None:
            raise HTTPException(
                status_code=404, detail=f"Investigation not found: {investigation_id}"
            )

        async def _sse() -> AsyncGenerator[str, None]:
            for t in rep.get("node_timings", []):
                yield f"event: node\ndata: {json.dumps(t)}\n\n"
            yield f"event: complete\ndata: {json.dumps({'status': rep['status']})}\n\n"

        return StreamingResponse(_sse(), media_type="text/event-stream")

    @app.get("/api/v1/investigations/{investigation_id}/evidence")
    def investigation_evidence(
        investigation_id: str,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        rep = svc.get_investigation(investigation_id)
        if rep is None:
            raise HTTPException(
                status_code=404, detail=f"Investigation not found: {investigation_id}"
            )
        return {
            "investigation_id": investigation_id,
            "evidence_items": rep.get("evidence_items", []),
            "historical_matches": rep.get("historical_matches", []),
            "runbook_references": rep.get("runbook_references", []),
            "verified_claims": rep.get("verified_claims", []),
        }

    @app.get("/api/v1/investigations/{investigation_id}/timeline")
    def investigation_timeline(
        investigation_id: str,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        rep = svc.get_investigation(investigation_id)
        if rep is None:
            raise HTTPException(
                status_code=404, detail=f"Investigation not found: {investigation_id}"
            )
        return {"investigation_id": investigation_id, "events": rep.get("timeline_events", [])}

    @app.get("/api/v1/investigations/{investigation_id}/topology")
    def investigation_topology(
        investigation_id: str,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        rep = svc.get_investigation(investigation_id)
        if rep is None:
            raise HTTPException(
                status_code=404, detail=f"Investigation not found: {investigation_id}"
            )
        return {
            "investigation_id": investigation_id,
            "is_causal": False,
            "edges": rep.get("dependency_edges", []),
            "ranked_candidates": rep.get("ranked_candidates", []),
        }

    @app.get("/api/v1/investigations/{investigation_id}/attribution")
    def investigation_attribution(
        investigation_id: str,
        service_id: str | None = Query(default=None),
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        out = svc.get_investigation_attribution(investigation_id, service_id=service_id)
        if out is None:
            raise HTTPException(
                status_code=404, detail=f"Investigation not found: {investigation_id}"
            )
        return out

    @app.get("/api/v1/investigations/{investigation_id}/export")
    def investigation_export(
        investigation_id: str,
        format: str = Query(
            default="markdown", pattern="^(markdown|json|slack|discord|pagerduty)$"
        ),
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> PlainTextResponse:
        require_role(principal, "viewer")
        res = svc.export_investigation(investigation_id, fmt=format)
        if res is None:
            raise HTTPException(
                status_code=404, detail=f"Investigation not found: {investigation_id}"
            )
        body, media_type = res
        ext = "md" if format == "markdown" else "json"
        return PlainTextResponse(
            content=body,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{investigation_id}.{ext}"'},
        )

    @app.get("/api/v1/monitoring/drift")
    def monitoring_drift(principal: AuthPrincipal = Depends(resolve_principal)) -> dict[str, Any]:
        require_role(principal, "viewer")
        data = svc.get_drift_report()
        if data is None:
            raise HTTPException(status_code=404, detail="Drift report artifact not available.")
        return data

    @app.get("/api/v1/models")
    def list_models(principal: AuthPrincipal = Depends(resolve_principal)) -> dict[str, Any]:
        require_role(principal, "viewer")
        return {"items": svc.list_models_and_experiments()}

    @app.get("/api/v1/models/{model_id}/metrics")
    def get_model_metrics(
        model_id: str,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        data = svc.get_model_metrics(model_id)
        if data is None:
            raise HTTPException(status_code=404, detail=f"Model/experiment not found: {model_id}")
        return data

    @app.get("/api/v1/knowledge/search")
    def search_knowledge(
        q: str = Query(min_length=1, max_length=500),
        top_k: int = Query(default=5, ge=1, le=20),
        method: str = Query(default="rrf_hybrid"),
        source_type: str | None = Query(default=None),
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        if method not in (
            "bm25_lexical",
            "tfidf_cosine",
            "rrf_hybrid",
            "qdrant_dense",
            "rrf_bm25_qdrant_dense",
        ):
            raise HTTPException(status_code=400, detail=f"Unsupported method: {method}")
        try:
            items = svc.search_knowledge(q, top_k=top_k, method=method, source_type=source_type)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {
            "query": q,
            "method": method,
            "items": items,
        }

    @app.post("/api/v1/knowledge/postmortems", status_code=status.HTTP_201_CREATED)
    def ingest_postmortem(
        body: PostmortemIngestRequest,
        request: Request,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "analyst")
        try:
            receipt = svc.ingest_postmortem(doc_id=body.doc_id, markdown=body.markdown)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        svc.record_audit(
            request.state.request_id,
            principal.role,
            "ingest_postmortem",
            str(receipt["doc_id"]),
        )
        return receipt

    @app.post("/api/v1/feedback", status_code=status.HTTP_201_CREATED)
    def post_feedback(
        body: FeedbackCreateRequest,
        request: Request,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "analyst")
        fb = svc.create_feedback(principal.role, body.model_dump())
        if fb is None:
            raise HTTPException(status_code=404, detail="Investigation not found")
        svc.record_audit(
            request.state.request_id,
            principal.role,
            "create_feedback",
            body.investigation_id,
        )
        return fb

    @app.post("/api/v1/webhooks/alertmanager", status_code=status.HTTP_202_ACCEPTED)
    async def alertmanager_webhook(
        payload: AlertmanagerWebhookPayload,
        request: Request,
        auto_investigate: bool = Query(default=False),
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "analyst")
        webhook_secret = os.getenv("OPSWEAVE_ALERTMANAGER_WEBHOOK_SECRET", "").strip()
        if webhook_secret:
            raw_body = await request.body()
            ok, reason = verify_webhook_signature(
                raw_body, request.headers.get(WEBHOOK_SIGNATURE_HEADER), webhook_secret
            )
            if not ok:
                metrics.webhook_rejections.labels(reason=reason).inc()
                svc.record_audit(
                    request.state.request_id,
                    principal.role,
                    "webhook_alertmanager_rejected",
                    reason,
                )
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=f"Webhook signature verification failed: {reason}",
                )
        incidents = parse_alertmanager_incidents(payload)
        created_ids: list[str] = []
        investigated_ids: list[str] = []
        for inc_payload in incidents:
            row = svc.create_incident(inc_payload)
            created_ids.append(row["incident_id"])
            svc.record_audit(
                request.state.request_id,
                principal.role,
                "webhook_alertmanager_ingest",
                row["incident_id"],
            )
            if auto_investigate:
                rep = svc.run_investigation(
                    row["incident_id"], idempotency_key=f"am:{row['incident_id']}"
                )
                if rep is not None:
                    investigated_ids.append(rep["investigation_id"])
        return {
            "accepted": len(created_ids),
            "incident_ids": created_ids,
            "investigation_ids": investigated_ids,
            "read_only": True,
        }

    @app.post("/api/v1/diff")
    def diff_windows(
        body: DiffWindowRequest,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        report = compare_snapshots(
            body.before, body.after, mode=body.mode, strict_baseline=body.strict_baseline
        )
        # Echoed so that a client can tell when an older backend ignored the setting.
        return {**report.model_dump(), "mode": body.mode}

    @app.post("/api/v1/verify")
    def verify_draft(
        body: VerifyDraftRequest,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        return verify_draft_against_snapshots(body.draft, body.before, body.after).model_dump()

    @app.post("/api/v1/doctor")
    def doctor_audit(
        body: DoctorAuditRequest,
        principal: AuthPrincipal = Depends(resolve_principal),
    ) -> dict[str, Any]:
        require_role(principal, "viewer")
        return audit_snapshot(body.snapshot).model_dump()

    return app


app = create_app(seed_on_startup=os.getenv("OPSWEAVE_SEED_ON_STARTUP", "false").lower() == "true")
