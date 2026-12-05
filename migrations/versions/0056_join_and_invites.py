"""Join codes, the seat project's company link, and re-showable invite links.

Revision ID: 0056
Revises: 0055

join_codes: a single-use code a member swaps (in a terminal) for their private seat project and key. Only the SHA-256 hash of the
code is stored, never the code. Each code is for one active member (user_id) of one company (org_id) and, optionally, one group
(team_id). It expires, can be used once (used_at) and can be withdrawn (withdrawn_at).
projects.seat_org_id: which company a seat project was made for (NULL for every other project), so a person has at most one seat
project per company and it can be found again after they leave. It is never returned by a company-facing route.
org_invites.token_enc: the invite token, encrypted, so "copy the link again" works for invites made from now on (the hash stays for
lookup). org_invites.refreshed_at: when the link was last replaced. Existing pending invites keep working; their link cannot be shown
again (token_enc is NULL) and the screen offers a new link.
A seat project already counting toward a group is linked to that group's company. Downgrade drops everything added (a join code or a stored link is a convenience, never a record that must survive).
"""

from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE join_codes (
            code_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            code_hash      TEXT NOT NULL UNIQUE,
            org_id         UUID NOT NULL REFERENCES organisations(org_id),
            team_id        UUID REFERENCES teams(team_id),
            user_id        UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            role           TEXT NOT NULL CONSTRAINT join_codes_role_check CHECK (role IN ('owner','admin','member','viewer')),
            made_by        UUID REFERENCES users(user_id) ON DELETE SET NULL,
            intended_email TEXT,
            intended_name  TEXT,
            created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires_at     TIMESTAMPTZ NOT NULL,
            used_at        TIMESTAMPTZ,
            withdrawn_at   TIMESTAMPTZ
        )""")
    op.execute("CREATE INDEX idx_join_codes_person ON join_codes (org_id, user_id) WHERE used_at IS NULL AND withdrawn_at IS NULL")
    op.execute("ALTER TABLE projects ADD COLUMN seat_org_id UUID REFERENCES organisations(org_id)")
    # a seat project already made (before this step existed) is linked to the company of the group it counts toward
    op.execute("UPDATE projects p SET seat_org_id = t.org_id FROM teams t WHERE p.kind = 'seat' AND p.contributes_to_team_id = t.team_id")
    op.execute("CREATE UNIQUE INDEX uq_projects_seat ON projects (owner_user_id, seat_org_id) WHERE kind = 'seat' AND seat_org_id IS NOT NULL")
    op.execute("ALTER TABLE org_invites ADD COLUMN token_enc TEXT")
    op.execute("ALTER TABLE org_invites ADD COLUMN refreshed_at TIMESTAMPTZ")


def downgrade() -> None:
    op.execute("ALTER TABLE org_invites DROP COLUMN refreshed_at")
    op.execute("ALTER TABLE org_invites DROP COLUMN token_enc")
    op.execute("DROP INDEX uq_projects_seat")
    op.execute("ALTER TABLE projects DROP COLUMN seat_org_id")
    op.execute("DROP TABLE join_codes")
