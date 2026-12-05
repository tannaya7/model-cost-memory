"""Teams inside a company, team plan limits, anonymised totals of departed members.

Revision ID: 0044
Revises: 0043

teams                    a named group in a company, with the plan its members use (a label the admin types)
memberships.team_id      the team a member is in (one at most); share_usage: the member counts personal-project totals toward it
org_invites.team_id      the team an invitee joins on accepting
projects.team_id         the team a company project belongs to
projects.contributes_to_team_id   a personal project whose TOTALS the owner chose to count toward their team
team_limits              the plan's session / weekly limit as the admin states it (mirrors usage_limits)
team_usage_archive       weekly totals of departed members, with no person attached

Nothing here stores text or a person's usage. Downgrade drops the columns and tables.
"""

from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE teams (
            team_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id      UUID NOT NULL REFERENCES organisations(org_id),
            name        TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 60),
            plan_name   TEXT CHECK (plan_name IS NULL OR length(plan_name) <= 80),
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            deleted_at  TIMESTAMPTZ
        )""")
    op.execute("CREATE UNIQUE INDEX uq_teams_org_name ON teams (org_id, lower(name)) WHERE deleted_at IS NULL")
    op.execute("ALTER TABLE memberships ADD COLUMN team_id UUID REFERENCES teams(team_id)")
    op.execute("ALTER TABLE memberships ADD COLUMN share_usage BOOLEAN NOT NULL DEFAULT false")
    op.execute("CREATE INDEX idx_memberships_team ON memberships (team_id) WHERE team_id IS NOT NULL")
    op.execute("ALTER TABLE org_invites ADD COLUMN team_id UUID REFERENCES teams(team_id)")
    op.execute("ALTER TABLE projects ADD COLUMN team_id UUID REFERENCES teams(team_id)")
    op.execute("ALTER TABLE projects ADD COLUMN contributes_to_team_id UUID REFERENCES teams(team_id)")
    op.execute("CREATE INDEX idx_projects_team ON projects (team_id) WHERE team_id IS NOT NULL")
    op.execute("CREATE INDEX idx_projects_contributes ON projects (contributes_to_team_id) WHERE contributes_to_team_id IS NOT NULL")
    op.execute("""
        CREATE TABLE team_limits (
            limit_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            team_id       UUID NOT NULL REFERENCES teams(team_id),
            window_hours  INTEGER NOT NULL CHECK (window_hours > 0),
            resets_at     TIMESTAMPTZ NOT NULL,
            measure       TEXT NOT NULL CHECK (measure IN ('USD','TOKENS','REQUESTS','PERCENT')),
            size          NUMERIC(16,4),
            reported_used NUMERIC(5,4) CHECK (reported_used IS NULL OR (reported_used >= 0 AND reported_used <= 1)),
            reported_at   TIMESTAMPTZ,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK (measure = 'PERCENT' OR size > 0)
        )""")
    op.execute("CREATE UNIQUE INDEX uq_team_limits_window ON team_limits (team_id, window_hours)")
    op.execute("""
        CREATE TABLE team_usage_archive (
            team_id     UUID NOT NULL REFERENCES teams(team_id),
            week_start  DATE NOT NULL,
            requests    BIGINT NOT NULL DEFAULT 0 CHECK (requests >= 0),
            tokens      BIGINT NOT NULL DEFAULT 0 CHECK (tokens >= 0),
            cost_usd    NUMERIC(14,6) NOT NULL DEFAULT 0 CHECK (cost_usd >= 0),
            PRIMARY KEY (team_id, week_start)
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE team_usage_archive")
    op.execute("DROP TABLE team_limits")
    op.execute("DROP INDEX idx_projects_contributes")
    op.execute("DROP INDEX idx_projects_team")
    op.execute("ALTER TABLE projects DROP COLUMN contributes_to_team_id")
    op.execute("ALTER TABLE projects DROP COLUMN team_id")
    op.execute("ALTER TABLE org_invites DROP COLUMN team_id")
    op.execute("DROP INDEX idx_memberships_team")
    op.execute("ALTER TABLE memberships DROP COLUMN share_usage")
    op.execute("ALTER TABLE memberships DROP COLUMN team_id")
    op.execute("DROP TABLE teams")
