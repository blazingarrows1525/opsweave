"""Versioned FastAPI v1 request/response schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class IncidentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_id: str | None = Field(default=None, max_length=160)
    source_dataset: str = Field(default="manual", max_length=64)
    source_case_id: str = Field(min_length=1, max_length=128)
    system_id: str = Field(default="ob", max_length=32)
    environment: str = Field(default="manual_submission", max_length=64)
    fault_type: str | None = Field(default=None, max_length=64)
    available_modalities: list[str] = Field(default_factory=lambda: ["metrics"])
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class InvestigationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str | None = Field(default=None, max_length=128)
    enable_verifier: bool = True
    require_human_review: bool = False
    min_top_score: float = Field(default=0.35, ge=0.0, le=1.0)
    min_margin: float = Field(default=0.10, ge=0.0, le=1.0)
    min_modalities: int = Field(default=1, ge=1, le=3)


class ReviewDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    notes: str = Field(default="", max_length=2000)


class FeedbackCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    investigation_id: str = Field(min_length=1, max_length=128)
    verdict: Literal["confirmed", "rejected", "inconclusive"]
    confirmed_service_id: str | None = Field(default=None, max_length=128)
    notes: str = Field(default="", max_length=2000)


class PaginatedResponse(BaseModel):
    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int


class TelemetryInvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_case_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._-]+$")
    system_id: str = Field(
        default="custom", min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$"
    )
    environment: str = Field(default="api_upload", max_length=64)
    format: Literal["tabular", "otlp"] = "tabular"
    alert_time: float | None = None
    metrics_csv: str | None = Field(default=None, max_length=512_000)
    logs_jsonl: str | None = Field(default=None, max_length=512_000)
    traces_csv: str | None = Field(default=None, max_length=512_000)
    prometheus_json: dict[str, Any] | None = None
    otlp_spans_json: dict[str, Any] | None = None
    otlp_logs_json: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)
    enable_verifier: bool = True
    require_human_review: bool = False
    min_top_score: float = Field(default=0.35, ge=0.0, le=1.0)
    min_margin: float = Field(default=0.10, ge=0.0, le=1.0)
    min_modalities: int = Field(default=1, ge=1, le=3)


class RetentionPurgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    older_than_days: int = Field(default=30, ge=1, le=3650)
    dry_run: bool = True
    include_pending_reviews: bool = False


class PostmortemIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    markdown: str = Field(min_length=1, max_length=65_536)
