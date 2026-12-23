"""SQLAlchemy 2.x ORM schema (SQLite local dev + PostgreSQL production compatible)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(tz=UTC)


class Base(DeclarativeBase):
    """Declarative base for OpsWeave persistent entities."""


class IncidentRow(Base):
    __tablename__ = "incidents"

    incident_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    source_dataset: Mapped[str] = mapped_column(String(64), index=True)
    source_case_id: Mapped[str] = mapped_column(String(128))
    system_id: Mapped[str] = mapped_column(String(32), index=True)
    environment: Mapped[str] = mapped_column(String(64), default="benchmark_rcaeval")
    fault_type: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    ground_truth_service_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    available_modalities: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(32), default="open", index=True)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class InvestigationRow(Base):
    __tablename__ = "investigations"

    investigation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("incidents.incident_id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(48), index=True)
    abstention_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    top_candidate_service_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    top_candidate_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    graph_version: Mapped[str] = mapped_column(String(64))
    provider_name: Mapped[str] = mapped_column(String(64))
    model_id: Mapped[str] = mapped_column(String(128))
    report_json: Mapped[dict[str, object]] = mapped_column(JSON)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class FeedbackRow(Base):
    __tablename__ = "feedback"

    feedback_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("investigations.investigation_id", ondelete="CASCADE"), index=True
    )
    analyst_role: Mapped[str] = mapped_column(String(32))
    verdict: Mapped[str] = mapped_column(String(32))  # confirmed | rejected | inconclusive
    confirmed_service_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class AuditLogRow(Base):
    __tablename__ = "audit_logs"

    audit_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    actor_role: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(96))
    target_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
