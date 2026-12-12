"""The company layout as a tree: groups can sit inside groups, and a manager can be limited to one part.

Revision ID: 0053
Revises: 0052

teams (shown to people as "groups") gain parent_id, kind (a display label such as Department or Team), depth (1 = directly under the
company) and position. A company with no nesting is simply every group at depth 1 with no parent: nothing about it changes.
org_node_closure lists, for every group, itself (depth 0) and every group above it; it is derived from parent_id by auth/tree.py,
the only writer. org_node_roles holds one scoped manager assignment per person per company.

Additive. Downgrade drops the new tables and columns and restores the old name rule (one group name per company); it refuses, with a
plain message, if two groups in different parts of one company now share a name, because the old rule would break.
"""

from alembic import op

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None

ZERO = "00000000-0000-0000-0000-000000000000"


def upgrade() -> None:
    op.execute("ALTER TABLE teams ADD COLUMN parent_id UUID REFERENCES teams(team_id)")
    op.execute("ALTER TABLE teams ADD COLUMN kind TEXT CONSTRAINT teams_kind_check CHECK (kind IS NULL OR length(btrim(kind)) BETWEEN 1 AND 40)")
    op.execute("ALTER TABLE teams ADD COLUMN depth SMALLINT NOT NULL DEFAULT 1 CONSTRAINT teams_depth_check CHECK (depth BETWEEN 1 AND 6)")
    op.execute("ALTER TABLE teams ADD COLUMN position INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE teams ADD CONSTRAINT teams_no_self_parent CHECK (parent_id IS NULL OR parent_id <> team_id)")
    op.execute("CREATE INDEX idx_teams_parent ON teams (parent_id) WHERE parent_id IS NOT NULL")
    op.execute("DROP INDEX uq_teams_org_name")
    op.execute(f"CREATE UNIQUE INDEX uq_teams_org_parent_name ON teams (org_id, COALESCE(parent_id, '{ZERO}'::uuid), lower(name)) WHERE deleted_at IS NULL")
    op.execute("""
        CREATE TABLE org_node_closure (
            org_id        UUID NOT NULL REFERENCES organisations(org_id),
            ancestor_id   UUID NOT NULL REFERENCES teams(team_id),
            descendant_id UUID NOT NULL REFERENCES teams(team_id),
            depth         SMALLINT NOT NULL CHECK (depth BETWEEN 0 AND 5),
            PRIMARY KEY (ancestor_id, descendant_id)
        )""")
    op.execute("CREATE INDEX idx_org_node_closure_descendant ON org_node_closure (descendant_id)")
    op.execute("CREATE INDEX idx_org_node_closure_org ON org_node_closure (org_id)")
    op.execute("INSERT INTO org_node_closure (org_id, ancestor_id, descendant_id, depth) SELECT org_id, team_id, team_id, 0 FROM teams")
    # A group made by any code path (including the old flat routes) always gets its own closure row; auth/tree.py adds the rows above it.
    op.execute("""
        CREATE FUNCTION mcm_team_self_closure() RETURNS trigger AS $fn$
        BEGIN
            INSERT INTO org_node_closure (org_id, ancestor_id, descendant_id, depth) VALUES (NEW.org_id, NEW.team_id, NEW.team_id, 0)
            ON CONFLICT DO NOTHING;
            RETURN NEW;
        END
        $fn$ LANGUAGE plpgsql""")
    op.execute("CREATE TRIGGER mcm_team_self_closure_ins AFTER INSERT ON teams FOR EACH ROW EXECUTE FUNCTION mcm_team_self_closure()")
    op.execute("""
        CREATE TABLE org_node_roles (
            org_id     UUID NOT NULL REFERENCES organisations(org_id),
            user_id    UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            node_id    UUID NOT NULL REFERENCES teams(team_id),
            role       TEXT NOT NULL CONSTRAINT org_node_roles_role_check CHECK (role IN ('manager')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_by UUID REFERENCES users(user_id) ON DELETE SET NULL,
            PRIMARY KEY (org_id, user_id)
        )""")
    op.execute("CREATE INDEX idx_org_node_roles_node ON org_node_roles (node_id)")


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM teams WHERE deleted_at IS NULL GROUP BY org_id, lower(name) HAVING count(*) > 1) THEN
                RAISE EXCEPTION 'Two groups in one company share a name in different parts of the layout. Rename one, then go back.';
            END IF;
        END $$""")
    op.execute("DROP TRIGGER mcm_team_self_closure_ins ON teams")
    op.execute("DROP FUNCTION mcm_team_self_closure()")
    op.execute("DROP TABLE org_node_roles")
    op.execute("DROP TABLE org_node_closure")
    op.execute("DROP INDEX uq_teams_org_parent_name")
    op.execute("CREATE UNIQUE INDEX uq_teams_org_name ON teams (org_id, lower(name)) WHERE deleted_at IS NULL")
    op.execute("DROP INDEX idx_teams_parent")
    op.execute("ALTER TABLE teams DROP CONSTRAINT teams_no_self_parent")
    for col in ("position", "depth", "kind", "parent_id"):
        op.execute(f"ALTER TABLE teams DROP COLUMN {col}")
