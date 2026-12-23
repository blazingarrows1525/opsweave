"""Add the incident status index declared by the models but missing from 0001."""

from __future__ import annotations

from alembic import op

revision = "0002_incident_status_index"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_incidents_status", "incidents", ["status"])


def downgrade() -> None:
    op.drop_index("ix_incidents_status", table_name="incidents")
