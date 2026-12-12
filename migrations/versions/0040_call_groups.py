"""Call groups: calls held, unnamed, until a person names them.

Revision ID: 0040
Revises: 0039

call_groups   one row per (project, keyed fingerprint of the developer's fixed instruction text). group_key is an HMAC under a
              per-project key, never the value the client sent; NULL once purged (a group not named and unseen for 90 days).
runs.job_id   now nullable: a call held in a group has no task yet. CHECK (job_id OR group_id) keeps every run attached to one.
runs.group_id the group a run came from (kept after the group is named, so the route is auditable).

The downgrade refuses while any run has no task, because dropping the column would orphan it: name or delete those groups first.
"""

from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE call_groups (
            group_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            project_id  TEXT NOT NULL REFERENCES projects(project_id),
            group_key   TEXT,
            key_id      TEXT NOT NULL DEFAULT 'v1',
            call_site   TEXT,
            model       TEXT,
            first_seen  TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_seen   TIMESTAMPTZ NOT NULL DEFAULT now(),
            run_count   INTEGER NOT NULL DEFAULT 0,
            sample      TEXT,
            status      TEXT NOT NULL DEFAULT 'candidate' CONSTRAINT call_groups_status_check
                        CHECK (status IN ('candidate','named','ignored','merged')),
            job_id      UUID REFERENCES jobs(job_id),
            merged_into UUID REFERENCES call_groups(group_id),
            UNIQUE (project_id, group_key)
        )""")
    op.execute("CREATE INDEX idx_call_groups_project_status ON call_groups(project_id, status)")
    op.execute("ALTER TABLE runs ADD COLUMN group_id UUID REFERENCES call_groups(group_id)")
    op.execute("ALTER TABLE runs ALTER COLUMN job_id DROP NOT NULL")
    op.execute("ALTER TABLE runs ADD CONSTRAINT runs_job_or_group_check CHECK (job_id IS NOT NULL OR group_id IS NOT NULL)")
    # runs is the table that grows: build its index without blocking writes. CONCURRENTLY cannot run inside a
    # transaction, hence the autocommit block (same as 0006).
    with op.get_context().autocommit_block():
        op.execute("CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_runs_group ON runs(group_id) WHERE group_id IS NOT NULL")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.exec_driver_sql("SELECT 1 FROM runs WHERE job_id IS NULL LIMIT 1").first():
        raise RuntimeError("cannot downgrade 0040: some runs are held in unnamed call groups (no task). "
                           "Name those groups, or delete the runs, first.")
    op.execute("ALTER TABLE runs DROP CONSTRAINT IF EXISTS runs_job_or_group_check")
    op.execute("ALTER TABLE runs ALTER COLUMN job_id SET NOT NULL")
    op.execute("DROP INDEX IF EXISTS idx_runs_group")
    op.execute("ALTER TABLE runs DROP COLUMN IF EXISTS group_id")
    op.execute("DROP TABLE IF EXISTS call_groups")
