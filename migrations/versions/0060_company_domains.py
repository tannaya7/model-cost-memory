"""Company email domains: prove a domain with a DNS TXT record, then let verified-address sign-ins join automatically.

Revision ID: 0060
Revises: 0059

org_domains: one row per (company, domain). `token` is the random value the owner publishes in a DNS TXT record; `verified_at` is set
only after a DNS lookup found it. `auto_join_enabled` is the owner's switch; `landing_group_id` is the group auto-joiners land in
(NULL = unassigned). A domain can be claimed by several companies, but only ONE company may hold it verified (partial unique index),
so nobody can take over a domain someone else already proved. Holds a domain, a token and times: no person.
Downgrade drops the table.
"""

from alembic import op

revision = "0060"
down_revision = "0059"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE org_domains (
            domain_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id            UUID NOT NULL REFERENCES organisations(org_id) ON DELETE CASCADE,
            domain            TEXT NOT NULL CONSTRAINT org_domains_domain_check CHECK (domain = lower(domain) AND domain LIKE '%.%'),
            token             TEXT NOT NULL,
            verified_at       TIMESTAMPTZ,
            auto_join_enabled BOOLEAN NOT NULL DEFAULT false,
            landing_group_id  UUID REFERENCES teams(team_id) ON DELETE SET NULL,
            created_by        UUID REFERENCES users(user_id) ON DELETE SET NULL,
            created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_org_domains UNIQUE (org_id, domain),
            CONSTRAINT org_domains_switch_check CHECK (NOT auto_join_enabled OR verified_at IS NOT NULL)
        )""")
    op.execute("CREATE UNIQUE INDEX uq_org_domains_verified ON org_domains (domain) WHERE verified_at IS NOT NULL")


def downgrade() -> None:
    op.execute("DROP TABLE org_domains")
