"""Rule checks: a task can be judged by rules the package runs.

Revision ID: 0043
Revises: 0042

jobs.check_kind        gains RULES (the package judges each answer locally and sends only pass or fail with short reason codes).
jobs.check_version     starts at 1 and is raised on every edit of the rules, so a result judged by older rules is never trusted.
runs.check_source      who decided the outcome of a rule-checked run: CLIENT_RULES (the package) or SERVER_RULES (the server, on
                       stored redacted output, lower confidence). NULL for every other run.

Downgrade turns RULES tasks into LATE_LABEL (their old results stay as they are) so no row ever breaks the narrower constraint.
"""

from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE jobs DROP CONSTRAINT jobs_check_kind_check")
    op.execute("""
        ALTER TABLE jobs ADD CONSTRAINT jobs_check_kind_check
            CHECK (check_kind IN ('ANSWER_KEY','TEST_COMMAND','SCHEMA','LATE_LABEL','RULES'))""")
    op.execute("ALTER TABLE jobs ADD COLUMN check_version INT NOT NULL DEFAULT 1")
    op.execute("ALTER TABLE runs ADD COLUMN check_source TEXT")


def downgrade() -> None:
    op.execute("UPDATE jobs SET check_kind = 'LATE_LABEL', check_config = '{}'::jsonb WHERE check_kind = 'RULES'")
    op.execute("ALTER TABLE jobs DROP CONSTRAINT jobs_check_kind_check")
    op.execute("""
        ALTER TABLE jobs ADD CONSTRAINT jobs_check_kind_check
            CHECK (check_kind IN ('ANSWER_KEY','TEST_COMMAND','SCHEMA','LATE_LABEL'))""")
    op.execute("ALTER TABLE jobs DROP COLUMN check_version")
    op.execute("ALTER TABLE runs DROP COLUMN check_source")
