"""Initial OpsWeave schema (incidents, investigations, feedback, audit_logs)."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("incident_id", sa.String(160), primary_key=True),
        sa.Column("source_dataset", sa.String(64), nullable=False),
        sa.Column("source_case_id", sa.String(128), nullable=False),
        sa.Column("system_id", sa.String(32), nullable=False),
        sa.Column("environment", sa.String(64), nullable=False),
        sa.Column("fault_type", sa.String(64), nullable=True),
        sa.Column("ground_truth_service_id", sa.String(128), nullable=True),
        sa.Column("available_modalities", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_incidents_source_dataset", "incidents", ["source_dataset"])
    op.create_index("ix_incidents_system_id", "incidents", ["system_id"])
    op.create_index("ix_incidents_fault_type", "incidents", ["fault_type"])

    op.create_table(
        "investigations",
        sa.Column("investigation_id", sa.String(128), primary_key=True),
        sa.Column(
            "incident_id",
            sa.String(160),
            sa.ForeignKey("incidents.incident_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(48), nullable=False),
        sa.Column("abstention_reason", sa.Text(), nullable=True),
        sa.Column("top_candidate_service_id", sa.String(128), nullable=True),
        sa.Column("top_candidate_score", sa.Float(), nullable=True),
        sa.Column("graph_version", sa.String(64), nullable=False),
        sa.Column("provider_name", sa.String(64), nullable=False),
        sa.Column("model_id", sa.String(128), nullable=False),
        sa.Column("report_json", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=True, unique=True),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_investigations_incident_id", "investigations", ["incident_id"])
    op.create_index("ix_investigations_status", "investigations", ["status"])

    op.create_table(
        "feedback",
        sa.Column("feedback_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "investigation_id",
            sa.String(128),
            sa.ForeignKey("investigations.investigation_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("analyst_role", sa.String(32), nullable=False),
        sa.Column("verdict", sa.String(32), nullable=False),
        sa.Column("confirmed_service_id", sa.String(128), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_feedback_investigation_id", "feedback", ["investigation_id"])

    op.create_table(
        "audit_logs",
        sa.Column("audit_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("request_id", sa.String(64), nullable=False),
        sa.Column("actor_role", sa.String(32), nullable=False),
        sa.Column("action", sa.String(96), nullable=False),
        sa.Column("target_id", sa.String(160), nullable=True),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_logs_request_id", "audit_logs", ["request_id"])


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("feedback")
    op.drop_table("investigations")
    op.drop_table("incidents")
