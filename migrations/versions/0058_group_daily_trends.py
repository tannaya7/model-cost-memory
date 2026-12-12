"""Daily spend and calls per company group, kept so the portal can show a trend and notice a spike without re-adding raw runs each time.

Revision ID: 0058
Revises: 0057

group_daily_trends: one row per group (team) per UTC day. spend is list-price dollars and calls is the number of calls for the group and
every group inside it. It holds ids and sums only: no person, no email, no project id. Rows are rebuilt from the runs table by
insights/portal_trends.py. Downgrade drops the table.
"""

from alembic import op

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE group_daily_trends (
            org_id      UUID NOT NULL REFERENCES organisations(org_id) ON DELETE CASCADE,
            group_id    UUID NOT NULL REFERENCES teams(team_id) ON DELETE CASCADE,
            day         DATE NOT NULL,
            spend       NUMERIC(14,4) NOT NULL DEFAULT 0 CONSTRAINT group_daily_trends_spend_check CHECK (spend >= 0),
            calls       INT NOT NULL DEFAULT 0 CONSTRAINT group_daily_trends_calls_check CHECK (calls >= 0),
            refreshed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_group_daily_trends PRIMARY KEY (group_id, day)
        )""")
    op.execute("CREATE INDEX idx_group_daily_trends_org_day ON group_daily_trends (org_id, day DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS group_daily_trends")
