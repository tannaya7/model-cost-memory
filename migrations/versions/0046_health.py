"""Claude Code health signals: 'something looks off here', never pass/fail.

Revision ID: 0046
Revises: 0045

runs.health_flags     short labels (TOOL_FAILED, API_ERROR, REFUSED) set from a tool's own telemetry. Free text on purpose:
                      the allowed values are enforced in code (otlp_health.py), so a new flag never needs a migration.
health_pending        a tool_result / api_error that arrived before its api_request run; applied when the run is created,
                      purged after ten minutes.
health_daily          API errors and refusals that never got a run, counted per project, UTC day, source and flag.
"""

from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE runs ADD COLUMN health_flags TEXT[] NOT NULL DEFAULT '{}'")
    op.execute("""
        CREATE TABLE health_pending (
            project_id  TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            request_id  TEXT NOT NULL,
            flag        TEXT NOT NULL,
            received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (project_id, request_id, flag)
        )""")
    op.execute("""
        CREATE TABLE health_daily (
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            day        DATE NOT NULL,
            source     TEXT NOT NULL,
            flag       TEXT NOT NULL,
            count      INTEGER NOT NULL DEFAULT 0 CHECK (count >= 0),
            PRIMARY KEY (project_id, day, source, flag)
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE health_daily")
    op.execute("DROP TABLE health_pending")
    op.execute("ALTER TABLE runs DROP COLUMN health_flags")
