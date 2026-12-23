"""Typed state and report schemas for the bounded LangGraph investigation workflow."""

from __future__ import annotations

from typing import Any, TypedDict

from pydantic import BaseModel, ConfigDict, Field

from opsweave.schemas.multimodal import (
    EvidenceItem,
    InvestigationStatus,
    SufficiencyDecision,
    VerifiedClaim,
)

GRAPH_VERSION = "opsweave_graph_v1.1.0"


class NodeTiming(BaseModel):
    """Per-node execution duration and status for observability and debugging."""

    model_config = ConfigDict(extra="forbid")

    node: str
    duration_ms: float = Field(ge=0.0)
    status: str = "ok"


class InvestigationReport(BaseModel):
    """Complete evidence-gated investigation output contract (Section 13.5)."""

    model_config = ConfigDict(extra="forbid")

    investigation_id: str
    incident_id: str
    system_id: str
    environment: str
    time_window_start_utc: str | None = None
    time_window_end_utc: str | None = None
    summary: str
    status: InvestigationStatus
    abstention_reason: str | None = None
    human_review_status: str = "not_required"
    human_review_notes: str = ""
    data_availability: list[str] = Field(default_factory=list)
    data_quality_warnings: list[str] = Field(default_factory=list)
    ranked_candidates: list[dict[str, Any]] = Field(default_factory=list)
    timeline_events: list[dict[str, Any]] = Field(default_factory=list)
    dependency_edges: list[dict[str, Any]] = Field(default_factory=list)
    evidence_items: list[EvidenceItem] = Field(default_factory=list)
    historical_matches: list[EvidenceItem] = Field(default_factory=list)
    runbook_references: list[EvidenceItem] = Field(default_factory=list)
    verified_claims: list[VerifiedClaim] = Field(default_factory=list)
    sufficiency: SufficiencyDecision
    read_only_next_checks: list[str] = Field(default_factory=list)
    provider_name: str
    model_id: str
    graph_version: str = GRAPH_VERSION
    prompt_version: str = "grounded_prompt_v1.0.0"
    corpus_version: str = "runbooks_v1.0.0"
    created_at_utc: str
    node_timings: list[NodeTiming] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class InvestigationState(TypedDict, total=False):
    """Bounded LangGraph state (stores compact summaries and evidence IDs, never raw arrays)."""

    investigation_id: str
    incident_id: str
    system_id: str
    environment: str
    time_window: dict[str, str | None]
    available_modalities: list[str]
    data_quality_report: dict[str, Any]
    metric_analysis: dict[str, Any]
    log_analysis: dict[str, Any]
    trace_analysis: dict[str, Any]
    timeline_events: list[dict[str, Any]]
    service_topology: dict[str, Any]
    ranked_candidates: list[dict[str, Any]]
    retrieved_incidents: list[dict[str, Any]]
    retrieved_runbooks: list[dict[str, Any]]
    evidence_pack: list[dict[str, Any]]
    hypotheses: dict[str, Any]
    verification_results: list[dict[str, Any]]
    contradiction_count: int
    sufficiency_decision: dict[str, Any]
    abstention_status: str
    abstention_reason: str | None
    human_review_status: str
    human_review_notes: str
    require_human_review: bool
    enable_verifier: bool
    retrieval_retries: int
    max_retrieval_retries: int
    report: dict[str, Any]
    node_timings: list[dict[str, Any]]
    errors: list[str]
    warnings: list[str]
    # Compact pre-extracted signal payload reference (no huge raw arrays stored in checkpoints)
    signal_summary_input: dict[str, Any]
    sufficiency_policy: dict[str, float | int]
