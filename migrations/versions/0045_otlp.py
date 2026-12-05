"""Flat-plan tools: the OTLP connection status.

Revision ID: 0045
Revises: 0044

projects.otlp_first_event_at / otlp_last_event_at   when a tool (Claude Code) first and last sent telemetry to
                                                    /v1/otlp (NULL = never). Drives "waiting for the first event".
"""

from alembic import op

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE projects ADD COLUMN otlp_first_event_at TIMESTAMPTZ")
    op.execute("ALTER TABLE projects ADD COLUMN otlp_last_event_at TIMESTAMPTZ")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN otlp_last_event_at")
    op.execute("ALTER TABLE projects DROP COLUMN otlp_first_event_at")
