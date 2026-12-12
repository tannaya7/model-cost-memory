"""Asking for Pro: a request a project owner makes, and the one-time notice that the plan changed.

Revision ID: 0047
Revises: 0046

Nobody pays inside the app. A person asks for Pro, pays the service owner outside the app, and the owner switches the
project; the request is then closed and the person sees a notice once.
"""

from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE plan_requests (
            request_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            project_id   TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            user_id      UUID REFERENCES users(user_id) ON DELETE SET NULL,
            status       TEXT NOT NULL DEFAULT 'pending'
                CONSTRAINT plan_requests_status_check CHECK (status IN ('pending','done','withdrawn')),
            requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            resolved_at  TIMESTAMPTZ
        )""")
    op.execute("CREATE UNIQUE INDEX uq_plan_requests_pending ON plan_requests (project_id) WHERE status = 'pending'")
    op.execute("""
        ALTER TABLE projects ADD COLUMN plan_notice TEXT
            CONSTRAINT projects_plan_notice_check CHECK (plan_notice IN ('pro','free'))""")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN plan_notice")
    op.execute("DROP TABLE plan_requests")
