"""Plan catalog, accounts, seat groups, and the advisor's own records.

Revision ID: 0055
Revises: 0054

plan_catalog: org_id NULL = the global dated default row; a company may add its own rows. org_accounts: one thing the company pays a
provider for (an API key or a group of subscription seats). org_account_nodes: how many of an account's seats sit in which group
(typed whole numbers, never tied to named people; effective-dated). projects.account_id and team_limits.seat_group_id link to them.
team_extra_usage, advisor_settings, advisor_scenarios and plan_advice_snapshots hold only what an admin typed or what the advisor computed
about a group. Nothing here stores text or a person's usage. The catalog rows are loaded by catalog/plans_loader.py, not here.
Downgrade drops everything added.
"""

from alembic import op

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None

ZERO = "00000000-0000-0000-0000-000000000000"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE plan_catalog (
            catalog_id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id                UUID REFERENCES organisations(org_id),
            plan_key              TEXT NOT NULL CHECK (length(plan_key) BETWEEN 1 AND 60),
            provider              TEXT NOT NULL CHECK (length(provider) BETWEEN 1 AND 60),
            name                  TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
            seat_kind             TEXT NOT NULL CONSTRAINT plan_catalog_seat_kind_check
                                  CHECK (seat_kind IN ('individual','team_standard','team_premium','enterprise','api')),
            fee_usd_month         NUMERIC(10,2) CHECK (fee_usd_month IS NULL OR fee_usd_month >= 0),
            fee_note              TEXT,
            multiple_of_reference NUMERIC(8,2),
            allowance_usd_week    NUMERIC(12,4),
            allowance_usd_month   NUMERIC(12,4),
            allowance_source      TEXT NOT NULL DEFAULT 'unknown' CONSTRAINT plan_catalog_allowance_source_check
                                  CHECK (allowance_source IN ('published','typed','calibrated','unknown')),
            min_seats             INTEGER,
            max_seats             INTEGER,
            source_label          TEXT,
            source_url            TEXT,
            as_of                 DATE,
            label                 TEXT,
            archived_at           TIMESTAMPTZ,
            created_at            TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute(f"CREATE UNIQUE INDEX uq_plan_catalog_key ON plan_catalog (COALESCE(org_id, '{ZERO}'::uuid), plan_key)")
    op.execute("""
        CREATE TABLE org_accounts (
            account_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id                  UUID NOT NULL REFERENCES organisations(org_id),
            name                    TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
            provider                TEXT NOT NULL CHECK (length(provider) BETWEEN 1 AND 60),
            kind                    TEXT NOT NULL CONSTRAINT org_accounts_kind_check CHECK (kind IN ('api_key','seat_group','other')),
            plan_id                 UUID REFERENCES plan_catalog(catalog_id),
            seats                   INTEGER CHECK (seats IS NULL OR seats >= 0),
            fee_usd_month_override  NUMERIC(10,2) CHECK (fee_usd_month_override IS NULL OR fee_usd_month_override >= 0),
            billing_cadence         TEXT NOT NULL DEFAULT 'monthly' CONSTRAINT org_accounts_cadence_check CHECK (billing_cadence IN ('monthly','annual')),
            renewal_date            DATE,
            home_node_id            UUID REFERENCES teams(team_id),
            archived_at             TIMESTAMPTZ,
            created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX idx_org_accounts_org ON org_accounts (org_id) WHERE archived_at IS NULL")
    op.execute("""
        CREATE TABLE org_account_nodes (
            seat_group_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            account_id     UUID NOT NULL REFERENCES org_accounts(account_id),
            node_id        UUID NOT NULL REFERENCES teams(team_id),
            seats          INTEGER NOT NULL CHECK (seats >= 0),
            effective_from DATE NOT NULL DEFAULT CURRENT_DATE,
            effective_to   DATE,
            CHECK (effective_to IS NULL OR effective_to >= effective_from)
        )""")
    op.execute("CREATE INDEX idx_org_account_nodes_node ON org_account_nodes (node_id)")
    op.execute("CREATE INDEX idx_org_account_nodes_account ON org_account_nodes (account_id)")
    op.execute("ALTER TABLE projects ADD COLUMN account_id UUID REFERENCES org_accounts(account_id)")
    op.execute("CREATE INDEX idx_projects_account ON projects (account_id) WHERE account_id IS NOT NULL")
    op.execute("ALTER TABLE team_limits ADD COLUMN seat_group_id UUID REFERENCES org_account_nodes(seat_group_id)")
    op.execute("""
        CREATE TABLE team_extra_usage (
            team_id             UUID NOT NULL REFERENCES teams(team_id),
            month               DATE NOT NULL,
            extra_usage_usd     NUMERIC(12,2) NOT NULL CHECK (extra_usage_usd >= 0),
            extra_price_vs_list NUMERIC(6,3),
            PRIMARY KEY (team_id, month)
        )""")
    op.execute("""
        CREATE TABLE advisor_settings (
            org_id                    UUID NOT NULL REFERENCES organisations(org_id),
            team_id                   UUID NOT NULL REFERENCES teams(team_id),
            skew_k                    NUMERIC(5,2) NOT NULL DEFAULT 1.6 CHECK (skew_k >= 1),
            growth_pct                NUMERIC(5,1) NOT NULL DEFAULT 25 CHECK (growth_pct >= 0),
            all_use_tracked_confirmed BOOLEAN NOT NULL DEFAULT false,
            PRIMARY KEY (org_id, team_id)
        )""")
    op.execute("""
        CREATE TABLE advisor_scenarios (
            scenario_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id      UUID NOT NULL REFERENCES organisations(org_id),
            name        TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
            choices     JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_by  UUID REFERENCES users(user_id) ON DELETE SET NULL,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX idx_advisor_scenarios_org ON advisor_scenarios (org_id)")
    op.execute("""
        CREATE TABLE plan_advice_snapshots (
            snapshot_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id              UUID NOT NULL REFERENCES organisations(org_id),
            team_id             UUID NOT NULL REFERENCES teams(team_id),
            computed_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
            seat_group_ids      JSONB NOT NULL DEFAULT '[]'::jsonb,
            recommended_plan_id UUID REFERENCES plan_catalog(catalog_id),
            cost_now            NUMERIC(12,2),
            cost_recommended    NUMERIC(12,2),
            saving_low          NUMERIC(12,2),
            saving_base         NUMERIC(12,2),
            saving_high         NUMERIC(12,2),
            confidence          TEXT,
            reasons             JSONB NOT NULL DEFAULT '[]'::jsonb,
            inputs_hash         TEXT,
            rule_version        TEXT,
            applied_at          TIMESTAMPTZ
        )""")
    op.execute("CREATE INDEX idx_plan_advice_snapshots_team ON plan_advice_snapshots (team_id, computed_at)")


def downgrade() -> None:
    for t in ("plan_advice_snapshots", "advisor_scenarios", "advisor_settings", "team_extra_usage"):
        op.execute(f"DROP TABLE {t}")
    op.execute("ALTER TABLE team_limits DROP COLUMN seat_group_id")
    op.execute("ALTER TABLE projects DROP COLUMN account_id")
    for t in ("org_account_nodes", "org_accounts", "plan_catalog"):
        op.execute(f"DROP TABLE {t}")
