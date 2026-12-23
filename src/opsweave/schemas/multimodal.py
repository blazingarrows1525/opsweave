"""Canonical multimodal, graph, evidence, and verification contracts (v1.1.0)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MULTIMODAL_SCHEMA_VERSION = "1.1.0"

EdgeSemantics = Literal[
    "observed_call",
    "temporal_association",
    "inferred",
    "analyst_confirmed",
]
TrustLevel = Literal[
    "untrusted_telemetry",
    "untrusted_document",
    "approved_runbook",
    "ml_prediction",
    "analyst_feedback",
]
InvestigationStatus = Literal[
    "SUPPORTED_HYPOTHESIS",
    "LOW_CONFIDENCE",
    "CONFLICTING_EVIDENCE",
    "INSUFFICIENT_EVIDENCE",
    "DATA_QUALITY_FAILURE",
    "REQUIRES_HUMAN_REVIEW",
]
ClaimKind = Literal["observation", "model_prediction", "derived_calculation", "interpretation"]


class LogTemplate(BaseModel):
    """Mined log template record (Drain3 or equivalent)."""

    model_config = ConfigDict(extra="forbid")

    template_id: str
    template_text: str
    parser_name: str = "drain3"
    parser_version: str = "0.9.11"
    normal_count: int = Field(ge=0)
    faulty_count: int = Field(ge=0)
    service_ids: list[str] = Field(default_factory=list)


class TraceEdgeSummary(BaseModel):
    """Observed inter-service dependency edge aggregated from distributed trace spans."""

    model_config = ConfigDict(extra="forbid")

    caller_service_id: str
    callee_service_id: str
    edge_semantics: EdgeSemantics = "observed_call"
    window_start_utc: datetime
    window_end_utc: datetime
    normal_call_count: int = Field(ge=0)
    faulty_call_count: int = Field(ge=0)
    normal_p95_duration_us: float | None = Field(default=None, ge=0.0)
    faulty_p95_duration_us: float | None = Field(default=None, ge=0.0)
    normal_error_count: int = Field(ge=0)
    faulty_error_count: int = Field(ge=0)
    source_ref: str
    provenance_method: str = "parent_span_join_v1"


class ServiceDependencyFact(BaseModel):
    """Temporal, provenance-aware graph edge (never implicitly causal)."""

    model_config = ConfigDict(extra="forbid")

    source_node_id: str
    target_node_id: str
    relation: Literal[
        "CALLS",
        "DEPENDS_ON",
        "AFFECTS",
        "OBSERVED_ON",
        "EMITTED_BY",
        "BELONGS_TO_TRACE",
        "PRECEDES",
        "FOLLOWS",
        "SUPPORTS",
        "CONTRADICTS",
        "DOCUMENTED_BY",
    ]
    edge_semantics: EdgeSemantics
    source_observation_id: str
    valid_from_utc: datetime
    valid_to_utc: datetime
    recorded_at_utc: datetime
    extraction_method: str
    confidence_flag: Literal["observed", "heuristic", "low", "verified"] = "observed"
    dataset_version: str


class EvidenceItem(BaseModel):
    """Typed, source-resolvable evidence record for RAG, reports, and claim verification."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str
    incident_id: str
    evidence_type: Literal[
        "metric_anomaly",
        "log_anomaly",
        "trace_anomaly",
        "topology_edge",
        "historical_incident",
        "runbook_chunk",
    ]
    source_uri: str
    exact_locator: str
    time_window_start_utc: datetime | None = None
    time_window_end_utc: datetime | None = None
    service_ids: list[str] = Field(default_factory=list)
    summary: str
    structured_facts: dict[str, Any] = Field(default_factory=dict)
    retrieval_method: str = "deterministic_extractor"
    retrieval_rank: int | None = Field(default=None, ge=1)
    relevance_score: float | None = None
    extraction_version: str = MULTIMODAL_SCHEMA_VERSION
    trust_level: TrustLevel = "untrusted_telemetry"
    redacted: bool = True
    integrity_sha256: str | None = None


class VerifiedClaim(BaseModel):
    """Single factual or interpretive claim audited against EvidenceItem references."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str
    claim_text: str
    claim_kind: ClaimKind
    cited_evidence_ids: list[str] = Field(default_factory=list)
    resolved_evidence_ids: list[str] = Field(default_factory=list)
    unresolved_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    supported: bool
    issues: list[str] = Field(default_factory=list)


class SufficiencyDecision(BaseModel):
    """Calibrated evidence-gating decision controlling report generation vs abstention."""

    model_config = ConfigDict(extra="forbid")

    status: InvestigationStatus
    top_candidate_service_id: str | None = None
    top_candidate_score: float | None = None
    margin_over_second: float | None = None
    modalities_present: list[str] = Field(default_factory=list)
    supporting_signal_count: int = Field(ge=0)
    contradiction_count: int = Field(ge=0)
    reasons: list[str] = Field(default_factory=list)
